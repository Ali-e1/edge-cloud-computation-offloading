"""Exercise three-tier parity, then sample each site's load during real requests."""

import json
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from urllib.error import HTTPError
from uuid import uuid4

from deploy.pilot_check import CONFIG, DATA, configure_link, corpus, endpoint, measure, read_json, remote


def check_load(site):
    url = endpoint(site) + "/health"
    payload = (DATA / "large/airplane.jpg").read_bytes()
    baseline = read_json(url)
    if baseline["active_requests"] or baseline["capacity"] != CONFIG[site]["capacity"]:
        raise RuntimeError(f"Unexpected idle load: {baseline}")

    def client():
        accepted = 0
        for _ in range(6):
            try:
                reply = remote(site, "classify", payload, str(uuid4()))
                if reply["payload_bytes"] != len(payload):
                    raise ValueError("Unexpected payload size")
                accepted += 1
            except HTTPError as exc:
                if exc.code != 503:
                    raise
        return accepted

    snapshots = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(client) for _ in range(8)]
        while any(not job.done() for job in futures):
            snapshots.append(read_json(url))
            sleep(0.005)
        completed = sum(job.result() for job in futures)
    deadline = monotonic() + 3
    while read_json(url)["active_requests"]:
        if monotonic() > deadline:
            raise RuntimeError(f"{site} did not return to idle")
        sleep(0.05)
    peak = max((s["active_requests"] for s in snapshots), default=0)
    cpu = max((s["cpu_pct"] for s in snapshots), default=0)
    if not completed or peak < baseline["capacity"] or cpu <= 0:
        raise RuntimeError(f"Insufficient load evidence: {site}, {peak=}, {cpu=}, {completed=}")
    return dict(capacity=baseline["capacity"], peak_active=peak, peak_cpu_pct=cpu,
                completed=completed, rejected_503=48 - completed, samples=len(snapshots))


def main():
    answers = corpus()
    for site in ("edge", "cloud"):
        configure_link(site)
    for path, expected in answers.items():
        data = (DATA / path).read_bytes()
        request_id = str(uuid4())
        for site in ("device", "edge", "cloud"):
            measure(site, "classify", data, request_id, expected)
    print(json.dumps({"parity_per_site": len(answers),
                      "load": {s: check_load(s) for s in ("edge", "cloud")}}))


if __name__ == "__main__":
    main()
