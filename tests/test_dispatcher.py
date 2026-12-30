"""Controlled-clock unit tests for app.dispatcher."""

from __future__ import annotations

from app.dispatcher import AdaptiveDispatcher, RemoteResponse, RoutingConfig
from app.workload import WORKLOAD_VERSION


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _config() -> RoutingConfig:
    return RoutingConfig(
        deadline_ms=1000.0,
        remote_timeout_ms=600.0,
        local_fallback_budget_ms={"small": 40.0, "large": 430.0},
        saturation_active_ratio=1.0,
        saturation_cpu_pct=90.0,
        edge_url="http://edge",
        cloud_url="http://cloud",
        ewma_alpha=0.5,
        health_ttl_s=1.0,
        breaker_failure_threshold=2,
        breaker_base_backoff_s=2.0,
        breaker_max_backoff_s=16.0,
    )


def _healthy(capacity: int = 1, active: int = 0, cpu_pct: float = 10.0) -> dict:
    return {
        "status": "ready",
        "active_requests": active,
        "capacity": capacity,
        "cpu_pct": cpu_pct,
    }


def _valid_payload(site: str, request_id: str, size: int) -> dict:
    return {
        "site": site,
        "request_id": request_id,
        "workload_version": WORKLOAD_VERSION,
        "label": "imagenet:1",
        "confidence": 0.9,
        "payload_bytes": size,
    }


def test_selects_lowest_latency_for_both_payload_classes():
    clock = FakeClock()
    health = {
        "http://edge": _healthy(capacity=1, active=0, cpu_pct=15.0),
        "http://cloud": _healthy(capacity=2, active=0, cpu_pct=15.0),
    }

    def invoke(url, data, req_id, timeout_s):
        site = "edge" if "edge" in url else "cloud"
        clock.advance(0.02)
        return RemoteResponse(200, _valid_payload(site, req_id, len(data)))

    dispatcher = AdaptiveDispatcher(
        _config(),
        clock=clock,
        health_fetcher=lambda url, _: health[url],
        remote_invoker=invoke,
        local_classifier=lambda data, req_id: _valid_payload("device", req_id, len(data)),
        initial_latencies_ms={
            ("device", "small"): 40.0,
            ("edge", "small"): 15.0,
            ("cloud", "small"): 55.0,
            ("device", "large"): 430.0,
            ("edge", "large"): 180.0,
            ("cloud", "large"): 120.0,
        },
    )

    small = dispatcher.dispatch(b"abc", request_id="r-small", payload_class="small")
    large = dispatcher.dispatch(b"abcdef", request_id="r-large", payload_class="large")

    assert small.final_site == "edge"
    assert small.attempts == 1
    assert small.on_time is True

    assert large.final_site == "cloud"
    assert large.attempts == 1
    assert large.on_time is True


def test_skips_saturated_edge_by_active_ratio_and_cpu():
    clock = FakeClock()
    health = {
        "http://edge": _healthy(capacity=1, active=1, cpu_pct=20.0),
        "http://cloud": _healthy(capacity=2, active=0, cpu_pct=95.0),
    }

    dispatcher = AdaptiveDispatcher(
        _config(),
        clock=clock,
        health_fetcher=lambda url, _: health[url],
        remote_invoker=lambda *_: (_ for _ in ()).throw(AssertionError("should not call remote")),
        local_classifier=lambda data, req_id: _valid_payload("device", req_id, len(data)),
        initial_latencies_ms={
            ("device", "small"): 40.0,
            ("edge", "small"): 10.0,
            ("cloud", "small"): 12.0,
        },
    )

    rec = dispatcher.dispatch(b"img", request_id="r-sat", payload_class="small")
    assert rec.final_site == "device"
    assert rec.load_snapshot["edge"]["reason"] == "saturated_active"
    assert rec.load_snapshot["cloud"]["reason"] == "saturated_cpu"


def test_remote_timeout_goes_directly_to_device_not_cloud():
    clock = FakeClock()
    called_urls: list[str] = []

    def invoke(url, data, req_id, timeout_s):
        called_urls.append(url)
        clock.advance(0.1)
        return RemoteResponse(0, error="TimeoutError")

    dispatcher = AdaptiveDispatcher(
        _config(),
        clock=clock,
        health_fetcher=lambda url, _: _healthy(capacity=2),
        remote_invoker=invoke,
        local_classifier=lambda data, req_id: _valid_payload("device", req_id, len(data)),
        initial_latencies_ms={
            ("device", "small"): 40.0,
            ("edge", "small"): 10.0,
            ("cloud", "small"): 20.0,
        },
    )

    rec = dispatcher.dispatch(b"img", request_id="r-timeout", payload_class="small")
    assert called_urls == ["http://edge"]
    assert rec.final_site == "device"
    assert rec.attempts == 2
    assert "fallback_device" in rec.reason


def test_edge_503_retries_once_on_cloud_with_same_request_id():
    clock = FakeClock()
    calls: list[tuple[str, str]] = []

    def invoke(url, data, req_id, timeout_s):
        calls.append((url, req_id))
        if "edge" in url:
            clock.advance(0.01)
            return RemoteResponse(503, error="http_503")
        clock.advance(0.05)
        return RemoteResponse(200, _valid_payload("cloud", req_id, len(data)))

    dispatcher = AdaptiveDispatcher(
        _config(),
        clock=clock,
        health_fetcher=lambda url, _: _healthy(capacity=2),
        remote_invoker=invoke,
        local_classifier=lambda data, req_id: _valid_payload("device", req_id, len(data)),
        initial_latencies_ms={
            ("device", "small"): 40.0,
            ("edge", "small"): 10.0,
            ("cloud", "small"): 30.0,
        },
    )

    rec = dispatcher.dispatch(b"img", request_id="r-503", payload_class="small")
    assert calls == [("http://edge", "r-503"), ("http://cloud", "r-503")]
    assert rec.final_site == "cloud"
    assert rec.attempts == 2
    assert rec.reason == "edge_503_retry_cloud"


def test_invalid_remote_reply_is_logged_and_falls_back_to_device():
    clock = FakeClock()
    dispatcher = AdaptiveDispatcher(
        _config(),
        clock=clock,
        health_fetcher=lambda url, _: _healthy(capacity=1),
        remote_invoker=lambda url, data, req_id, _: RemoteResponse(
            200, _valid_payload("edge", "wrong-id", len(data))
        ),
        local_classifier=lambda data, req_id: _valid_payload("device", req_id, len(data)),
        initial_latencies_ms={
            ("device", "small"): 40.0,
            ("edge", "small"): 10.0,
            ("cloud", "small"): 50.0,
        },
    )

    rec = dispatcher.dispatch(b"img", request_id="r-mismatch", payload_class="small")
    assert rec.final_site == "device"
    assert rec.late_or_duplicate == [{"site": "edge", "reason": "request_id_mismatch"}]


def test_reserve_boundary_starts_locally_immediately():
    clock = FakeClock()
    cfg = RoutingConfig(
        deadline_ms=40.0,
        remote_timeout_ms=600.0,
        local_fallback_budget_ms={"small": 40.0, "large": 430.0},
        saturation_active_ratio=1.0,
        saturation_cpu_pct=90.0,
    )
    dispatcher = AdaptiveDispatcher(
        cfg,
        clock=clock,
        health_fetcher=lambda *_: (_ for _ in ()).throw(AssertionError("should not probe health")),
        remote_invoker=lambda *_: (_ for _ in ()).throw(AssertionError("should not call remote")),
        local_classifier=lambda data, req_id: _valid_payload("device", req_id, len(data)),
    )

    rec = dispatcher.dispatch(b"img", request_id="r-reserve", payload_class="small")
    assert rec.chosen_site == "device"
    assert rec.final_site == "device"
    assert rec.reason == "below_local_reserve"
    assert rec.attempts == 1


def test_offline_breaker_opens_serves_locally_and_recovers():
    clock = FakeClock()
    online = {"edge": False, "cloud": False}

    def fetch_health(url, _):
        site = "edge" if "edge" in url else "cloud"
        if not online[site]:
            raise OSError("link down")
        return _healthy(capacity=1)

    def invoke(url, data, req_id, timeout_s):
        site = "edge" if "edge" in url else "cloud"
        if not online[site]:
            return RemoteResponse(0, error="OSError")
        return RemoteResponse(200, _valid_payload(site, req_id, len(data)))

    dispatcher = AdaptiveDispatcher(
        _config(),
        clock=clock,
        health_fetcher=fetch_health,
        remote_invoker=invoke,
        local_classifier=lambda data, req_id: (clock.advance(0.04), _valid_payload("device", req_id, len(data)))[1],
        initial_latencies_ms={
            ("device", "small"): 40.0,
            ("edge", "small"): 10.0,
            ("cloud", "small"): 25.0,
        },
    )

    # First two failures trip both breakers open.
    r1 = dispatcher.dispatch(b"img", request_id="r-1", payload_class="small")
    clock.advance(0.1)
    r2 = dispatcher.dispatch(b"img", request_id="r-2", payload_class="small")
    assert r1.final_site == "device"
    assert r2.final_site == "device"
    assert dispatcher.breakers["edge"].state == "open"
    assert dispatcher.breakers["cloud"].state == "open"

    # During sustained outage within backoff window, requests stay local immediately.
    clock.advance(0.5)
    r3 = dispatcher.dispatch(b"img", request_id="r-3", payload_class="small")
    assert r3.final_site == "device"
    assert r3.load_snapshot["edge"]["reason"] == "breaker_open"

    # Restore links and advance past backoff so half-open probe recovers offloading.
    online["edge"] = True
    online["cloud"] = True
    clock.advance(3.0)
    r4 = dispatcher.dispatch(b"img", request_id="r-4", payload_class="small")
    assert r4.final_site == "edge"
    assert dispatcher.breakers["edge"].state == "closed"
