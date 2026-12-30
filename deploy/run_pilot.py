"""Host entry point. Only the standard library and Docker Compose are required."""

import argparse
import json
import math
import os
import statistics
import subprocess
from collections import defaultdict
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "config/topology.json").read_text())


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, **kwargs)


def validate_trace(rows, repetitions):
    images = json.loads((ROOT / "data/known_answers.json").read_text())["answers"]
    keys = set(product(("original", "calibrated"), ("classify", "stats"), images, range(repetitions)))
    if len(rows) != len(keys) or len({r["request_id"] for r in rows}) != len(rows):
        raise ValueError("Incomplete trace or repeated request ID")
    orders = defaultdict(list)
    for r in rows:
        key = r["profile"], r["task"], r["image"], r["trial"]
        if key not in keys or r["validated"] is not True:
            raise ValueError(f"Duplicate, unexpected or unvalidated pair: {key}")
        keys.remove(key)
        if r["payload_bytes"] != images[r["image"]]["payload_bytes"]:
            raise ValueError(f"Wrong payload size: {key}")
        for field in ("device_ms", "edge_ms", "echo_rtt_ms", "device_worker_ms", "edge_worker_ms"):
            if not math.isfinite(r[field]) or r[field] < 0:
                raise ValueError(f"Invalid timing: {key} {field}")
        orders[key[:3]].append(r["first"])
    balanced = ["device"] * (repetitions // 2) + ["edge"] * (repetitions // 2)
    if any(sorted(sites) != balanced for sites in orders.values()):
        raise ValueError("Unbalanced site order")


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["profile"], row["task"], row["image"].split("/")[0]].append(row)
    for key, group in sorted(groups.items()):
        medians = [statistics.median(r[site + "_ms"] for r in group) for site in ("device", "edge")]
        wins = sum(r["edge_ms"] < r["device_ms"] for r in group)
        print(*key, f"device {medians[0]:.2f} ms, edge {medians[1]:.2f} ms, edge wins {wins}/{len(group)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "results/pilot.jsonl")
    args = parser.parse_args()
    if args.summary_only:
        rows = [json.loads(line) for line in args.output.read_text().splitlines()]
        validate_trace(rows, max(row["trial"] for row in rows) + 1)
        summarize(rows)
        return
    if args.repetitions < 2 or args.repetitions % 2:
        parser.error("Use a positive even repetition count so each input runs in both orders")
    compose("build", "device")
    compose("up", "--wait", "-d", "--build", "edge", "link")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    temporary = args.output.with_suffix(".jsonl.partial")
    with temporary.open("w", encoding="utf-8", newline="\n") as out:
        for profile in ("original", "calibrated"):
            device = CONFIG["original" if profile == "original" else "device"]
            env = dict(os.environ, DEVICE_PERIOD=str(device["period_us"]),
                       DEVICE_QUOTA=str(device["quota_us"]))
            print(f"Running {profile} profile...", flush=True)
            compose("run", "--rm", "--no-deps", "-T", "device", "python", "-m",
                    "deploy.benchmark", profile, str(args.repetitions), env=env, stdout=out)
    rows = [json.loads(line) for line in temporary.read_text().splitlines()]
    validate_trace(rows, args.repetitions)
    temporary.replace(args.output)
    summarize(rows)


if __name__ == "__main__":
    main()
