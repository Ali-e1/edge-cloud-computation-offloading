"""Shared pilot validation and Toxiproxy setup. All user requests go via link."""

import hashlib
import json
import math
import os
from pathlib import Path
from time import perf_counter
from urllib.request import Request, urlopen
from uuid import uuid4

from app.workload import WORKLOAD_VERSION, analyze_image_stats, classify_image, expected_confidence

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CONFIG = json.loads((ROOT / "config/topology.json").read_text())
ADMIN = "http://link:8474"


def corpus():
    manifest = json.loads((DATA / "known_answers.json").read_text())
    hashes = json.loads((DATA / "sha256.json").read_text())
    answers = manifest["answers"]
    if (manifest["workload_version"] != WORKLOAD_VERSION or len(answers) != 60
            or set(hashes) != set(answers) | {manifest["model"]}):
        raise ValueError("Unexpected workload version or incomplete dataset")
    for path, digest in hashes.items():
        if hashlib.sha256((DATA / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch: {path}")
    return answers


def read_json(request, timeout=15):
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def post_json(path, body):
    return read_json(Request(ADMIN + path, data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"}))


def endpoint(site):
    return f"http://link:{CONFIG[site]['port']}"


def configure_link(site, profile=None):
    config = CONFIG[site]
    profile = profile or config
    route = f"/proxies/{site}"
    port = os.environ.get("UPSTREAM_PORT", "8080")
    proxy = {"name": site, "listen": f"0.0.0.0:{config['port']}", "upstream": f"{site}:{port}"}
    post_json("/populate", [proxy])
    actual = read_json(ADMIN + route)
    if actual["upstream"] != proxy["upstream"] or not actual["enabled"]:
        post_json(route, {**proxy, "enabled": True})
    current = {t["name"] for t in read_json(ADMIN + route + "/toxics")}
    for suffix, kind, stream, attrs in [
        ("delay", "latency", "downstream", {"latency": profile["delay_ms"], "jitter": 0}),
        ("upload", "bandwidth", "upstream", {"rate": profile["upload_kbps"]}),
    ]:
        name = f"{site}-{suffix}"
        path = route + "/toxics" + ("/" + name if name in current else "")
        post_json(path, {"name": name, "type": kind, "stream": stream,
                         "toxicity": 1.0, "attributes": attrs})
    health = read_json(endpoint(site) + "/health")
    if (health.get("site_id") != site or health.get("status") != "ready"
            or health.get("workload_version") != WORKLOAD_VERSION
            or health.get("intra_op_num_threads") != config["threads"]):
        raise RuntimeError(f"Unexpected health response: {health}")
    return health


def remote(site, task, payload, request_id, timeout=15):
    response = read_json(Request(
        endpoint(site) + "/" + task, data=payload,
        headers={"X-Request-ID": request_id,
                 "Content-Type": "application/octet-stream" if task == "echo" else "image/jpeg"},
    ), timeout=timeout)
    if response.get("site_id") != site or response.get("request_id") != request_id:
        raise ValueError(f"Incorrect site or request ID: {response}")
    return response


def echo(site):
    payload = bytes(range(256))
    request_id = str(uuid4())
    started = perf_counter()
    result = remote(site, "echo", payload, request_id)
    if result.get("payload_bytes") != len(payload) or result.get("sha256") != hashlib.sha256(payload).hexdigest():
        raise ValueError("Invalid binary echo")
    return {**result, "echo_rtt_ms": (perf_counter() - started) * 1000}


def measure(site, task, payload, request_id, expected):
    started = perf_counter()
    if site != "device":
        result = remote(site, task, payload, request_id)
    elif task == "classify":
        result = classify_image(payload, intra_op_num_threads=CONFIG["device"]["threads"])
        result["workload_version"] = WORKLOAD_VERSION
    else:
        result = analyze_image_stats(payload)
    if (result["payload_bytes"] != len(payload) or len(payload) != expected["payload_bytes"]
            or not math.isfinite(result["latency_ms"]) or result["latency_ms"] < 0):
        raise ValueError(f"Invalid size or runtime: {request_id}")
    if task == "classify":
        if (result["workload_version"] != WORKLOAD_VERSION or result["label"] != expected["label"]
                or not math.isclose(result["confidence"], expected_confidence(expected),
                                    abs_tol=1e-7, rel_tol=0)):
            raise ValueError(f"Prediction mismatch: {request_id} {result}")
    elif (result["workload_version"] != "image-stats-v1" or result["width"] < 1
          or result["height"] < 1 or len(result["rgb_means"]) != 3 or len(result["rgb_stds"]) != 3):
        raise ValueError(f"Invalid statistics: {request_id}")
    return result, (perf_counter() - started) * 1000


def compare_stats(local, remote_result):
    keys = ("width", "height", "aspect_ratio", "rgb_means", "rgb_stds",
            "grayscale_brightness", "grayscale_contrast")
    for name in keys:
        if local[name] != remote_result[name]:
            raise ValueError(f"Statistics differ: {name}")


def main():
    answers = corpus()
    configure_link("edge")
    summary = echo("edge")
    checks = []
    for path, expected in answers.items():
        payload = (DATA / path).read_bytes()
        result, elapsed = measure("edge", "classify", payload, str(uuid4()), expected)
        checks.append({"image": path, "label": result["label"], "payload_bytes": len(payload),
                       "worker_ort_ms": result["latency_ms"], "edge_e2e_ms": elapsed})
    payload = (DATA / "small/cat.jpg").read_bytes()
    stats = remote("edge", "stats", payload, str(uuid4()))
    compare_stats(analyze_image_stats(payload), stats)
    print(json.dumps({**summary, "workload_version": WORKLOAD_VERSION, "classify": checks,
                      "stats": stats["workload_version"], "edge_delay_ms": CONFIG["edge"]["delay_ms"],
                      "edge_upload_kbps": CONFIG["edge"]["upload_kbps"]}))


if __name__ == "__main__":
    main()
