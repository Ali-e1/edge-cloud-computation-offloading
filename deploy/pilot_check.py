"""Configure the pilot edge link, then verify health, echo, and /classify."""

import hashlib
import json
from pathlib import Path
from time import perf_counter
from urllib.request import Request, urlopen
from uuid import uuid4


ADMIN = "http://link:8474"
EDGE = "http://link:18080"
DATA_DIR = Path("/data")

# Local Wi-Fi edge baseline: 5 ms downstream delay, 5,120 KB/s (~40 Mbps) upload cap.
EDGE_DELAY_MS = 5
EDGE_UPLOAD_KBPS = 5120


def read_json(request):
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def post_json(path, body):
    request = Request(
        ADMIN + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    return read_json(request)


def configure_link():
    proxy = {"name": "edge", "listen": "0.0.0.0:18080", "upstream": "edge:8080"}
    post_json("/populate", [proxy])
    route = "/proxies/edge"
    current = {toxic["name"] for toxic in read_json(ADMIN + route + "/toxics")}
    for name, kind, stream, attributes in [
        ("edge-delay", "latency", "downstream", {"latency": EDGE_DELAY_MS, "jitter": 0}),
        ("edge-upload", "bandwidth", "upstream", {"rate": EDGE_UPLOAD_KBPS}),
    ]:
        path = route + "/toxics"
        if name in current:
            path += "/" + name
        post_json(
            path,
            {"name": name, "type": kind, "stream": stream, "toxicity": 1.0,
             "attributes": attributes},
        )


def verify_classify(known):
    checks = []
    for relative, expected in known["answers"].items():
        payload = (DATA_DIR / relative).read_bytes()
        request_id = str(uuid4())
        request = Request(
            EDGE + "/classify",
            data=payload,
            headers={"Content-Type": "image/jpeg", "X-Request-ID": request_id},
        )
        started = perf_counter()
        result = read_json(request)
        elapsed_ms = (perf_counter() - started) * 1000
        if (
            result.get("site_id") != "edge"
            or result.get("request_id") != request_id
            or result.get("workload_version") != known["workload_version"]
            or result.get("label") != expected["label"]
            or result.get("payload_bytes") != expected["payload_bytes"]
        ):
            raise RuntimeError(f"Classify verification failed for {relative}: {result!r}")
        checks.append({
            "image": relative,
            "label": result["label"],
            "payload_bytes": result["payload_bytes"],
            "worker_ort_ms": round(result["latency_ms"], 2),
            "edge_e2e_ms": round(elapsed_ms, 2),
        })
    return checks


def main():
    configure_link()
    health = read_json(EDGE + "/health")
    if health.get("site_id") != "edge" or health.get("status") != "ready":
        raise RuntimeError(f"Unexpected edge health reply: {health!r}")

    payload = bytes(range(256))
    request_id = str(uuid4())
    request = Request(
        EDGE + "/echo",
        data=payload,
        headers={"Content-Type": "application/octet-stream", "X-Request-ID": request_id},
    )
    expected = {
        "site_id": "edge",
        "request_id": request_id,
        "payload_bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
    started = perf_counter()
    result = read_json(request)
    if result != expected:
        raise RuntimeError(f"Echo verification failed: {result!r}")
    echo_ms = (perf_counter() - started) * 1000

    summary = {
        **result,
        "workload_version": health.get("workload_version"),
        "edge_delay_ms": EDGE_DELAY_MS,
        "edge_upload_kbps": EDGE_UPLOAD_KBPS,
        "echo_rtt_ms": round(echo_ms, 2),
    }

    known_path = DATA_DIR / "known_answers.json"
    if known_path.is_file():
        known = json.loads(known_path.read_text())
        summary["classify"] = verify_classify(known)

    print(json.dumps(summary))


if __name__ == "__main__":
    main()
