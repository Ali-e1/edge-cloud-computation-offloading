"""Device-side checks for the fixed edge-crash and link-cut sequences."""

import json
import sys
from contextlib import ExitStack
from time import monotonic
from urllib.error import URLError
from uuid import uuid4

from deploy.pilot_check import (
    ADMIN, CONFIG, DATA, configure_link, corpus, endpoint, measure, post_json,
    read_json, remote,
)

IMAGE = "large/cat.jpg"
SITES = ("edge", "cloud")


def expect_disconnect(call):
    try:
        call()
    except (ConnectionError, URLError) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(cause, ConnectionError):
            return type(cause).__name__
        raise
    raise RuntimeError("The supposedly disconnected site replied")


def classify(site, payload, expected, request_id):
    result, elapsed = measure(site, "classify", payload, request_id, expected)
    return {"site": site, "request_id": request_id, "label": result["label"],
            "confidence": result["confidence"], "validated_ms": round(elapsed, 2)}


def crash(request_id):
    expected = corpus()[IMAGE]
    payload = (DATA / IMAGE).read_bytes()
    configure_link("edge")
    for site in ("device", "edge"):
        classify(site, payload, expected, str(uuid4()))
    routing = CONFIG["routing"]
    started = monotonic()
    deadline = started + routing["deadline_ms"] / 1000
    reserve_ms = routing["local_fallback_budget_ms"][IMAGE.split("/")[0]]
    attempt_deadline = min(started + routing["remote_timeout_ms"] / 1000, deadline - reserve_ms / 1000)
    cap = attempt_deadline - monotonic()
    if cap <= 0:
        raise RuntimeError("The scripted remote attempt has no time remaining")
    failure = expect_disconnect(lambda: remote("edge", "classify", payload, request_id, timeout=cap))
    disconnected = monotonic()
    failed_ms = (disconnected - started) * 1000
    if disconnected > attempt_deadline:
        raise RuntimeError(f"Edge disconnect missed the first-attempt budget: {failed_ms:.2f} ms")
    local = classify("device", payload, expected, request_id)
    finished = monotonic()
    if finished > deadline:
        raise RuntimeError("Validated local fallback missed the original deadline")
    return {"image": IMAGE, "request_id": request_id, "deadline_ms": routing["deadline_ms"],
            "remote_attempt_cap_ms": round(cap * 1000, 2), "edge_error": failure,
            "edge_failure_ms": round(failed_ms, 2), "local_fallback": local,
            "end_to_end_ms": round((finished - started) * 1000, 2)}


def set_link(site, enabled):
    state = post_json(f"/proxies/{site}", {"enabled": enabled})
    if state["name"] != site or state["enabled"] is not enabled:
        raise RuntimeError(f"Proxy {site} failed to change state: {state}")


def offline():
    answers = corpus()
    for site in SITES:
        configure_link(site)
    with ExitStack() as restore:
        for site in SITES:
            restore.callback(set_link, site, True)
            set_link(site, False)
        errors = {site: expect_disconnect(lambda: read_json(endpoint(site) + "/health", timeout=1))
                  for site in SITES}
        local = []
        for path in ("small/cat.jpg", IMAGE, "small/apple.jpg"):
            result = classify("device", (DATA / path).read_bytes(), answers[path], str(uuid4()))
            local.append({"image": path, **result})
    recovered = {}
    for site in SITES:
        proxy = read_json(ADMIN + "/proxies/" + site)
        health = read_json(endpoint(site) + "/health")
        if not proxy["enabled"] or health["site_id"] != site or health["status"] != "ready":
            raise RuntimeError(f"Failed to restore {site}")
        recovered[site] = classify(site, (DATA / IMAGE).read_bytes(), answers[IMAGE], str(uuid4()))
    return {"disabled_health_errors": errors, "offline_local": local, "restored_calls": recovered}


if __name__ == "__main__":
    if sys.argv[1:] == ["offline"]:
        print(json.dumps(offline()))
    elif len(sys.argv) == 3 and sys.argv[1] == "crash":
        print(json.dumps(crash(sys.argv[2])))
    else:
        raise SystemExit("Use offline or crash REQUEST_ID")
