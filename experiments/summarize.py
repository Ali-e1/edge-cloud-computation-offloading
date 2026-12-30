"""Summarize Part 04 experiment traces, verify accounting, and render plots."""

from __future__ import annotations

import argparse
import csv
import json
import math
import platform
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def load_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    return records


def classify_record(rec: dict[str, Any]) -> str:
    """Classify each unique request into on_time, late_correct, or failed."""
    result = rec.get("result") or {}
    label = result.get("label")
    valid = isinstance(label, str) and label.startswith("imagenet:")
    if not valid:
        return "failed"
    if bool(rec.get("on_time", False)):
        return "on_time"
    return "late_correct"


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return math.nan
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(ordered[lo])
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo))


def summarize_records(records: list[dict[str, Any]], *, scenario: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[str(rec.get("policy", "unknown"))].append(rec)

    host_meta = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }
    rows: list[dict[str, Any]] = []

    for policy, items in sorted(grouped.items()):
        # Deduplicate by request_id for the core accounting invariant.
        unique_by_id: dict[str, dict[str, Any]] = {}
        duplicates = 0
        for rec in items:
            req_id = str(rec["request_id"])
            if req_id in unique_by_id:
                duplicates += 1
            else:
                unique_by_id[req_id] = rec

        counts = Counter(classify_record(r) for r in unique_by_id.values())
        total_issued = len(unique_by_id)
        on_time = counts["on_time"]
        late_correct = counts["late_correct"]
        failed = counts["failed"]

        if on_time + late_correct + failed != total_issued:
            raise AssertionError(
                f"Accounting invariant violated for {scenario}/{policy}: "
                f"{on_time} + {late_correct} + {failed} != {total_issued}"
            )

        latencies = [float(r["total_ms"]) for r in unique_by_id.values() if "total_ms" in r]
        sites = Counter(str(r.get("final_site", "unknown")) for r in unique_by_id.values())
        retries = sum(max(0, int(r.get("attempts", 1)) - 1) for r in unique_by_id.values())
        overheads = [
            float(r["decision_overhead_ms"])
            for r in unique_by_id.values()
            if r.get("decision_overhead_ms") is not None
        ]

        rows.append(
            {
                "scenario": scenario,
                "policy": policy,
                "total_issued": total_issued,
                "duplicates_ignored": duplicates,
                "on_time": on_time,
                "late_correct": late_correct,
                "failed": failed,
                "unique_correct_rate": (on_time + late_correct) / total_issued if total_issued else 0.0,
                "on_time_rate": on_time / total_issued if total_issued else 0.0,
                "median_ms": percentile(latencies, 50),
                "p95_ms": percentile(latencies, 95),
                "site_device": sites["device"],
                "site_edge": sites["edge"],
                "site_cloud": sites["cloud"],
                "retries": retries,
                "mean_decision_overhead_ms": sum(overheads) / len(overheads) if overheads else 0.0,
                "host_machine": host_meta["machine"],
                "host_platform": host_meta["platform"],
            }
        )
    return rows


def render_plots(rows: list[dict[str, Any]], out_dir: Path) -> list[Path]:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return []

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    # 1. On-time completion rate by scenario and policy.
    labels = [f"{r['scenario']}\n{r['policy']}" for r in rows]
    rates = [r["on_time_rate"] * 100.0 for r in rows]
    if labels:
        fig, ax = plt.subplots(figsize=(max(8, len(labels) * 0.65), 4.5))
        ax.bar(labels, rates)
        ax.set_ylabel("On-Time Rate (%)")
        ax.set_ylim(0, 105)
        ax.set_title("On-Time Completion Rate by Scenario & Policy")
        ax.tick_params(axis="x", rotation=45, labelsize=8)
        fig.tight_layout()
        p = out_dir / "on_time_rate.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        written.append(p)

    # 2. Median vs p95 latency.
    medians = [r["median_ms"] for r in rows]
    p95s = [r["p95_ms"] for r in rows]
    if labels:
        x = range(len(labels))
        fig, ax = plt.subplots(figsize=(max(8, len(labels) * 0.65), 4.5))
        ax.plot(list(x), medians, marker="o", label="Median (ms)")
        ax.plot(list(x), p95s, marker="s", label="p95 (ms)")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=8)
        ax.set_ylabel("Latency (ms)")
        ax.set_title("End-to-End Latency (Median & p95)")
        ax.legend()
        fig.tight_layout()
        p = out_dir / "latency_summary.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        written.append(p)

    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument("--traces", nargs="*", type=Path, help="Explicit JSONL trace paths")
    parser.add_argument("--csv-out", type=Path, default=ROOT / "results" / "summary.csv")
    args = parser.parse_args()

    trace_paths = args.traces or sorted(args.results_dir.glob("*.jsonl"))
    all_rows: list[dict[str, Any]] = []
    for path in trace_paths:
        if path.name == "pilot.jsonl" or not path.exists():
            continue
        scenario = path.stem
        all_rows.extend(summarize_records(load_records(path), scenario=scenario))

    args.csv_out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "scenario",
        "policy",
        "total_issued",
        "duplicates_ignored",
        "on_time",
        "late_correct",
        "failed",
        "unique_correct_rate",
        "on_time_rate",
        "median_ms",
        "p95_ms",
        "site_device",
        "site_edge",
        "site_cloud",
        "retries",
        "mean_decision_overhead_ms",
        "host_machine",
        "host_platform",
    ]
    with args.csv_out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    plots = render_plots(all_rows, args.results_dir / "plots")
    print(f"Wrote {len(all_rows)} summary rows to {args.csv_out}")
    if plots:
        print("Plots:", ", ".join(str(p) for p in plots))


if __name__ == "__main__":
    main()
