"""Adaptive request dispatcher with EWMA latency tracking, health caching,
circuit breakers, and deadline-aware failover across device, edge, and cloud."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from app.workload import WORKLOAD_VERSION, classify_image

TOPOLOGY_PATH = Path(__file__).resolve().parents[1] / "config" / "topology.json"
REMOTE_SITES = ("edge", "cloud")


@dataclass(frozen=True)
class RoutingConfig:
    deadline_ms: float
    remote_timeout_ms: float
    local_fallback_budget_ms: dict[str, float]
    saturation_active_ratio: float
    saturation_cpu_pct: float
    edge_url: str = "http://127.0.0.1:18080"
    cloud_url: str = "http://127.0.0.1:18081"
    ewma_alpha: float = 0.3
    health_ttl_s: float = 1.0
    health_timeout_s: float = 0.5
    breaker_failure_threshold: int = 2
    breaker_base_backoff_s: float = 2.0
    breaker_max_backoff_s: float = 16.0

    @classmethod
    def from_topology(cls, path: Path | str = TOPOLOGY_PATH) -> "RoutingConfig":
        data = json.loads(Path(path).read_text())
        routing = data["routing"]
        edge_port = data["edge"]["port"]
        cloud_port = data["cloud"]["port"]
        return cls(
            deadline_ms=float(routing["deadline_ms"]),
            remote_timeout_ms=float(routing["remote_timeout_ms"]),
            local_fallback_budget_ms={
                k: float(v) for k, v in routing["local_fallback_budget_ms"].items()
            },
            saturation_active_ratio=float(routing["saturation_active_ratio"]),
            saturation_cpu_pct=float(routing["saturation_cpu_pct"]),
            edge_url=f"http://127.0.0.1:{edge_port}",
            cloud_url=f"http://127.0.0.1:{cloud_port}",
        )

    def site_url(self, site_id: str) -> str:
        if site_id == "edge":
            return self.edge_url
        if site_id == "cloud":
            return self.cloud_url
        raise ValueError(f"Unknown remote site: {site_id}")


@dataclass
class HealthReading:
    timestamp: float
    status: str
    active_requests: int
    capacity: int
    cpu_pct: float

    @property
    def active_ratio(self) -> float:
        if self.capacity <= 0:
            return math.inf
        return self.active_requests / self.capacity


@dataclass
class CircuitBreaker:
    failure_threshold: int = 2
    base_backoff_s: float = 2.0
    max_backoff_s: float = 16.0
    state: str = "closed"
    consecutive_failures: int = 0
    backoff_s: float = 0.0
    open_until: float = 0.0

    def allow_request(self, now: float) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open" and now >= self.open_until:
            self.state = "half_open"
            return True
        return False

    def record_success(self) -> None:
        self.state = "closed"
        self.consecutive_failures = 0
        self.backoff_s = 0.0
        self.open_until = 0.0

    def record_failure(self, now: float) -> None:
        if self.state == "half_open":
            self.backoff_s = min(
                self.max_backoff_s,
                max(self.base_backoff_s, self.backoff_s * 2.0),
            )
            self.state = "open"
            self.open_until = now + self.backoff_s
            return
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.backoff_s = self.base_backoff_s
            self.state = "open"
            self.open_until = now + self.backoff_s


@dataclass
class RemoteResponse:
    status_code: int
    payload: dict[str, Any] | None = None
    error: str | None = None


def validate_result(
    payload: Mapping[str, Any] | None,
    *,
    expected_site: str,
    expected_request_id: str,
    expected_payload_bytes: int,
    expected_workload_version: str = WORKLOAD_VERSION,
) -> tuple[bool, str]:
    if not isinstance(payload, Mapping):
        return False, "non_mapping_payload"
    if payload.get("site") != expected_site:
        return False, "site_mismatch"
    if payload.get("request_id") != expected_request_id:
        return False, "request_id_mismatch"
    if payload.get("workload_version") != expected_workload_version:
        return False, "workload_version_mismatch"
    if payload.get("payload_bytes") != expected_payload_bytes:
        return False, "payload_bytes_mismatch"
    label = payload.get("label")
    if not isinstance(label, str) or not label.startswith("imagenet:"):
        return False, "invalid_label"
    confidence = payload.get("confidence")
    if not isinstance(confidence, (int, float)) or not (0.0 <= float(confidence) <= 1.0):
        return False, "invalid_confidence"
    return True, "ok"


def _default_health_fetcher(url: str, timeout_s: float) -> dict[str, Any]:
    req = urllib.request.Request(f"{url}/health", method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _default_remote_invoker(
    url: str,
    image_bytes: bytes,
    request_id: str,
    timeout_s: float,
) -> RemoteResponse:
    req = urllib.request.Request(
        f"{url}/",
        data=image_bytes,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Request-ID": request_id,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return RemoteResponse(status_code=resp.status, payload=body)
    except urllib.error.HTTPError as exc:
        return RemoteResponse(status_code=exc.code, error=f"http_{exc.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return RemoteResponse(status_code=0, error=type(exc).__name__)


def _default_local_classifier(
    image_bytes: bytes,
    request_id: str,
) -> dict[str, Any]:
    result = classify_image(image_bytes)
    return {
        **result,
        "site": "device",
        "request_id": request_id,
        "workload_version": WORKLOAD_VERSION,
    }


@dataclass
class DispatchRecord:
    request_id: str
    payload_class: str
    chosen_site: str
    final_site: str
    reason: str
    attempts: int
    total_ms: float
    on_time: bool
    decision_time: float
    load_snapshot: dict[str, Any]
    latency_estimates_ms: dict[str, float]
    result: dict[str, Any]
    late_or_duplicate: list[dict[str, Any]] = field(default_factory=list)


class AdaptiveDispatcher:
    def __init__(
        self,
        config: RoutingConfig | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        health_fetcher: Callable[[str, float], dict[str, Any]] = _default_health_fetcher,
        remote_invoker: Callable[[str, bytes, str, float], RemoteResponse] = _default_remote_invoker,
        local_classifier: Callable[[bytes, str], dict[str, Any]] = _default_local_classifier,
        initial_latencies_ms: Mapping[tuple[str, str], float] | None = None,
    ) -> None:
        self.config = config or RoutingConfig.from_topology()
        self.clock = clock
        self.health_fetcher = health_fetcher
        self.remote_invoker = remote_invoker
        self.local_classifier = local_classifier

        self.ewma_ms: dict[tuple[str, str], float] = dict(initial_latencies_ms or {})
        self.health_cache: dict[str, HealthReading] = {}
        self.breakers: dict[str, CircuitBreaker] = {
            site: CircuitBreaker(
                failure_threshold=self.config.breaker_failure_threshold,
                base_backoff_s=self.config.breaker_base_backoff_s,
                max_backoff_s=self.config.breaker_max_backoff_s,
            )
            for site in REMOTE_SITES
        }
        self.logs: list[DispatchRecord] = []

    def _update_ewma(self, site_id: str, payload_class: str, sample_ms: float) -> None:
        key = (site_id, payload_class)
        if key not in self.ewma_ms:
            self.ewma_ms[key] = sample_ms
            return
        a = self.config.ewma_alpha
        self.ewma_ms[key] = a * sample_ms + (1.0 - a) * self.ewma_ms[key]

    def _estimate_latency_ms(self, site_id: str, payload_class: str) -> float:
        key = (site_id, payload_class)
        if key in self.ewma_ms:
            return self.ewma_ms[key]
        if site_id == "device":
            return self.config.local_fallback_budget_ms.get(payload_class, 430.0)
        return self.config.local_fallback_budget_ms.get(payload_class, 430.0) * 0.5

    def _get_health(self, site_id: str, now: float) -> HealthReading | None:
        cached = self.health_cache.get(site_id)
        if cached is not None and (now - cached.timestamp) <= self.config.health_ttl_s:
            return cached
        breaker = self.breakers[site_id]
        if not breaker.allow_request(now):
            return None
        try:
            raw = self.health_fetcher(self.config.site_url(site_id), self.config.health_timeout_s)
            reading = HealthReading(
                timestamp=now,
                status=str(raw.get("status", "unavailable")),
                active_requests=int(raw.get("active_requests", 0)),
                capacity=int(raw.get("capacity", 0)),
                cpu_pct=float(raw.get("cpu_pct", 100.0)),
            )
            self.health_cache[site_id] = reading
            if reading.status == "ready":
                breaker.record_success()
            else:
                breaker.record_failure(now)
            return reading
        except Exception:
            breaker.record_failure(now)
            self.health_cache.pop(site_id, None)
            return None

    def _is_eligible(self, site_id: str, now: float) -> tuple[bool, str, HealthReading | None]:
        breaker = self.breakers[site_id]
        if breaker.state == "open" and now < breaker.open_until:
            return False, "breaker_open", self.health_cache.get(site_id)
        reading = self._get_health(site_id, now)
        if reading is None:
            return False, "health_missing", None
        if (now - reading.timestamp) > self.config.health_ttl_s:
            return False, "health_stale", reading
        if reading.status != "ready":
            return False, "unhealthy", reading
        if reading.active_ratio >= self.config.saturation_active_ratio:
            return False, "saturated_active", reading
        if reading.cpu_pct >= self.config.saturation_cpu_pct:
            return False, "saturated_cpu", reading
        return True, "eligible", reading

    def dispatch(
        self,
        image_bytes: bytes,
        *,
        request_id: str,
        payload_class: str,
    ) -> DispatchRecord:
        started = self.clock()
        deadline = started + (self.config.deadline_ms / 1000.0)
        reserve_ms = self.config.local_fallback_budget_ms[payload_class]

        remaining_ms = (deadline - self.clock()) * 1000.0
        estimates = {
            site: self._estimate_latency_ms(site, payload_class)
            for site in ("device", *REMOTE_SITES)
        }
        load_snapshot: dict[str, Any] = {}
        late_or_duplicate: list[dict[str, Any]] = []

        if remaining_ms <= reserve_ms + 1e-6:
            chosen_site = "device"
            reason = "below_local_reserve"
        else:
            candidates = ["device"]
            for site in REMOTE_SITES:
                eligible, status_reason, reading = self._is_eligible(site, started)
                load_snapshot[site] = {
                    "eligible": eligible,
                    "reason": status_reason,
                    "breaker": self.breakers[site].state,
                    "active_requests": None if reading is None else reading.active_requests,
                    "capacity": None if reading is None else reading.capacity,
                    "cpu_pct": None if reading is None else reading.cpu_pct,
                }
                if eligible:
                    candidates.append(site)
            chosen_site = min(candidates, key=lambda s: estimates[s])
            reason = "lowest_predicted_latency" if chosen_site != "device" else "default_device"

        attempts = 0
        final_site = chosen_site
        final_result: dict[str, Any] | None = None

        if chosen_site != "device":
            attempts += 1
            remaining_ms = (deadline - self.clock()) * 1000.0
            timeout_ms = min(self.config.remote_timeout_ms, max(0.0, remaining_ms - reserve_ms))
            if timeout_ms <= 0.0:
                reason = "no_remote_budget_left"
            else:
                t0 = self.clock()
                resp = self.remote_invoker(
                    self.config.site_url(chosen_site),
                    image_bytes,
                    request_id,
                    timeout_ms / 1000.0,
                )
                elapsed_ms = (self.clock() - t0) * 1000.0

                if resp.status_code == 200:
                    ok, val_reason = validate_result(
                        resp.payload,
                        expected_site=chosen_site,
                        expected_request_id=request_id,
                        expected_payload_bytes=len(image_bytes),
                    )
                    if ok and resp.payload is not None:
                        self.breakers[chosen_site].record_success()
                        self._update_ewma(chosen_site, payload_class, elapsed_ms)
                        final_result = dict(resp.payload)
                    else:
                        late_or_duplicate.append({"site": chosen_site, "reason": val_reason})
                        self.breakers[chosen_site].record_failure(self.clock())
                        reason = f"invalid_remote_result:{val_reason}"
                elif chosen_site == "edge" and resp.status_code == 503:
                    # Edge-local overload: allow one retry on reachable cloud if time permits.
                    now = self.clock()
                    remaining_ms = (deadline - now) * 1000.0
                    cloud_ok, _, _ = self._is_eligible("cloud", now)
                    if cloud_ok and remaining_ms > reserve_ms and attempts < 2:
                        attempts += 1
                        cloud_timeout_ms = min(
                            self.config.remote_timeout_ms, remaining_ms - reserve_ms
                        )
                        t1 = self.clock()
                        cloud_resp = self.remote_invoker(
                            self.config.site_url("cloud"),
                            image_bytes,
                            request_id,
                            cloud_timeout_ms / 1000.0,
                        )
                        cloud_elapsed_ms = (self.clock() - t1) * 1000.0
                        if cloud_resp.status_code == 200:
                            ok, val_reason = validate_result(
                                cloud_resp.payload,
                                expected_site="cloud",
                                expected_request_id=request_id,
                                expected_payload_bytes=len(image_bytes),
                            )
                            if ok and cloud_resp.payload is not None:
                                self.breakers["cloud"].record_success()
                                self._update_ewma("cloud", payload_class, cloud_elapsed_ms)
                                final_site = "cloud"
                                final_result = dict(cloud_resp.payload)
                                reason = "edge_503_retry_cloud"
                            else:
                                self.breakers["cloud"].record_failure(self.clock())
                                reason = f"cloud_invalid:{val_reason}"
                        else:
                            self.breakers["cloud"].record_failure(self.clock())
                            reason = "edge_503_cloud_failed_fallback_device"
                    else:
                        reason = "edge_503_fallback_device"
                else:
                    # Transport failure or timeout: go directly to device.
                    self.breakers[chosen_site].record_failure(self.clock())
                    reason = f"remote_failure_{resp.error or resp.status_code}_fallback_device"

        if final_result is None:
            attempts = min(attempts + 1, 2)
            final_site = "device"
            t_local = self.clock()
            local_res = self.local_classifier(image_bytes, request_id)
            local_elapsed_ms = (self.clock() - t_local) * 1000.0
            self._update_ewma("device", payload_class, local_elapsed_ms)
            final_result = dict(local_res)

        finished = self.clock()
        total_ms = (finished - started) * 1000.0
        on_time = finished <= deadline

        record = DispatchRecord(
            request_id=request_id,
            payload_class=payload_class,
            chosen_site=chosen_site,
            final_site=final_site,
            reason=reason,
            attempts=attempts,
            total_ms=total_ms,
            on_time=on_time,
            decision_time=started,
            load_snapshot=load_snapshot,
            latency_estimates_ms=estimates,
            result=final_result,
            late_or_duplicate=late_or_duplicate,
        )
        self.logs.append(record)
        return record
