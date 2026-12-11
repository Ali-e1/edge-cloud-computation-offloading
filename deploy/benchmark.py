"""Warm, counterbalanced paired measurements inside the CPU-limited device."""

import json
import os
import platform
import random
import resource
import sys
from pathlib import Path
from uuid import uuid4

from deploy.pilot_check import CONFIG, DATA, compare_stats, configure_link, corpus, echo, measure


def benchmark(profile, repetitions):
    device = CONFIG["device"] if profile == "calibrated" else CONFIG["original"]
    link = CONFIG["edge"] if profile == "calibrated" else CONFIG["original"]
    limits = Path("/sys/fs/cgroup/cpu.max").read_text().split()
    if limits != [str(device["quota_us"]), str(device["period_us"])]:
        raise RuntimeError(f"Unexpected CPU limits: {limits}")
    if int(os.environ["INTRA_OP_NUM_THREADS"]) != CONFIG["device"]["threads"]:
        raise RuntimeError("Device thread count mismatch")
    answers = corpus()
    health = configure_link("edge", link)
    # Exercise each code path before starting the timer, including model loading.
    for site in ("device", "edge"):
        for task in ("classify", "stats"):
            measure(site, task, (DATA / "small/cat.jpg").read_bytes(),
                    str(uuid4()), answers["small/cat.jpg"])
    common = dict(profile=profile, arch=platform.machine(), device_quota_us=int(limits[0]),
                  device_period_us=int(limits[1]), device_threads=CONFIG["device"]["threads"],
                  edge_threads=health["intra_op_num_threads"], delay_ms=link["delay_ms"],
                  upload_kbps=link["upload_kbps"])
    images = sorted(answers)
    random.Random(42).shuffle(images)
    for trial in range(repetitions):
        for index, name in enumerate(images):
            payload = (DATA / name).read_bytes()
            probe = echo("edge")
            for task in ("classify", "stats"):
                request_id = str(uuid4())
                sites = ("device", "edge") if (trial + index) % 2 == 0 else ("edge", "device")
                runs = {s: measure(s, task, payload, request_id, answers[name]) for s in sites}
                local, local_ms = runs["device"]
                edge, edge_ms = runs["edge"]
                if task == "stats":
                    compare_stats(local, edge)
                    output = {"width": local["width"], "height": local["height"],
                              "grayscale_brightness": local["grayscale_brightness"]}
                else:
                    output = {"label": local["label"], "device_confidence": local["confidence"],
                              "edge_confidence": edge["confidence"]}
                yield dict(**common, **output, trial=trial, request_id=request_id, task=task,
                           workload_version=local["workload_version"], image=name,
                           payload_bytes=len(payload), first=sites[0], validated=True,
                           echo_id=probe["request_id"], echo_rtt_ms=probe["echo_rtt_ms"],
                           device_ms=local_ms, edge_ms=edge_ms, device_worker_ms=local["latency_ms"],
                           edge_worker_ms=edge["latency_ms"],
                           device_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    try:
        for record in benchmark(sys.argv[1], int(sys.argv[2])):
            print(json.dumps(record, allow_nan=False), flush=True)
    finally:
        if sys.argv[1] == "original":
            configure_link("edge")
