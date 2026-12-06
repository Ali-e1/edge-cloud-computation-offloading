"""Configure the pilot edge link, then verify a binary request through it."""

import hashlib
import json
from time import perf_counter
from urllib.request import Request, urlopen
from uuid import uuid4


ADMIN = "http://link:8474"
EDGE = "http://link:18080"


def read_json(request):
    with urlopen(request, timeout=10) as response:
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
        ("edge-delay", "latency", "downstream", {"latency": 20, "jitter": 0}),
        ("edge-upload", "bandwidth", "upstream", {"rate": 1024}),
    ]:
        path = route + "/toxics"
        if name in current:
            path += "/" + name
        post_json(
            path,
            {"name": name, "type": kind, "stream": stream, "toxicity": 1.0,
             "attributes": attributes},
        )


def main():
    configure_link()
    if read_json(EDGE + "/health") != {"site_id": "edge", "status": "ready"}:
        raise RuntimeError("Unexpected edge health reply")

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
    elapsed_ms = (perf_counter() - started) * 1000
    print(json.dumps({**result, "echo_rtt_ms": round(elapsed_ms, 2)}))


if __name__ == "__main__":
    main()
