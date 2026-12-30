"""Replay frozen workload sequences across policies and Part 04 scenarios."""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from typing import Any

from app.dispatcher import AdaptiveDispatcher, RemoteResponse, RoutingConfig
from app.workload import WORKLOAD_VERSION, classify_image

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ("device", "edge", "cloud", "adaptive")


def discover_samples(data_dir: Path) -> list[tuple[str, Path]]:
    samples: list[tuple[str, Path]] = []
    for payload_class in ("small", "large"):
        folder = data_dir / payload_class
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                samples.append((payload_class, path))
    return samples


def build_sequence(
    samples: list[tuple[str, Path]],
    *,
    count: int,
    seed: int,
) -> list[tuple[str, Path]]:
    if not samples:
        raise FileNotFoundError("No sample images found under data/small or data/large")
    rng = random.Random(seed)
    return [rng.choice(samples) for _ in range(count)]


def _forced_config(base: RoutingConfig, policy: str) -> RoutingConfig:
    if policy == "edge":
        return RoutingConfig(
            **{
                **base.__dict__,
                "local_fallback_budget_ms": {"small": 0.0, "large": 0.0},
            }
        )
    if policy == "cloud":
        return RoutingConfig(
            **{
                **base.__dict__,
                "local_fallback_budget_ms": {"small": 0.0, "large": 0.0},
            }
        )
    return base


def _remote_invoker_for_policy(policy: str):
    from app.dispatcher import _default_remote_invoker

    def invoke(url: str, image_bytes: bytes, request_id: str, timeout_s: float) -> RemoteResponse:
        return _default_remote_invoker(url, image_bytes, request_id, timeout_s)

    return invoke


def run_scenario(
    *,
    scenario: str,
    policies: list[str],
    count: int,
    seed: int,
    data_dir: Path,
    out_path: Path,
    warmup: bool = True,
    simulate_offline_at: int | None = None,
    recover_at: int | None = None,
) -> list[dict[str, Any]]:
    base_cfg = RoutingConfig.from_topology()
    samples = discover_samples(data_dir)
    sequence = build_sequence(samples, count=count, seed=seed)

    if warmup:
        warm_class, warm_path = samples[0]
        classify_image(warm_path.read_bytes())
        _ = warm_class

    records: list[dict[str, Any]] = []
    for policy in policies:
        cfg = _forced_config(base_cfg, policy)
        dispatcher = AdaptiveDispatcher(cfg)

        for idx, (payload_class, path) in enumerate(sequence):
            payload = path.read_bytes()
            request_id = f"{scenario}-{policy}-{seed}-{idx:04d}"

            # Optional offline/reconnect simulation for dry runs without live link cuts.
            if simulate_offline_at is not None and idx >= simulate_offline_at:
                if recover_at is None or idx < recover_at:
                    for breaker in dispatcher.breakers.values():
                        breaker.state = "open"
                        breaker.open_until = time.monotonic() + 60.0

            t0 = time.monotonic()
            if policy == "device":
                local_res = classify_image(payload)
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                on_time = elapsed_ms <= cfg.deadline_ms
                rec = {
                    "scenario": scenario,
                    "policy": policy,
                    "seed": seed,
                    "index": idx,
                    "request_id": request_id,
                    "payload_class": payload_class,
                    "sample": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                    "chosen_site": "device",
                    "final_site": "device",
                    "reason": "forced_device",
                    "attempts": 1,
                    "total_ms": elapsed_ms,
                    "on_time": on_time,
                    "decision_overhead_ms": 0.0,
                    "result": {
                        **local_res,
                        "site": "device",
                        "request_id": request_id,
                        "workload_version": WORKLOAD_VERSION,
                    },
                }
            else:
                if policy == "edge":
                    dispatcher.ewma_ms[("edge", payload_class)] = 1.0
                    dispatcher.ewma_ms[("cloud", payload_class)] = 1e9
                    dispatcher.ewma_ms[("device", payload_class)] = 1e9
                elif policy == "cloud":
                    dispatcher.ewma_ms[("cloud", payload_class)] = 1.0
                    dispatcher.ewma_ms[("edge", payload_class)] = 1e9
                    dispatcher.ewma_ms[("device", payload_class)] = 1e9

                t_dec = time.monotonic()
                dispatch_rec = dispatcher.dispatch(
                    payload,
                    request_id=request_id,
                    payload_class=payload_class,
                )
                decision_overhead_ms = max(0.0, (time.monotonic() - t_dec) * 1000.0 - dispatch_rec.total_ms)
                rec = {
                    "scenario": scenario,
                    "policy": policy,
                    "seed": seed,
                    "index": idx,
                    "request_id": request_id,
                    "payload_class": payload_class,
                    "sample": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                    "chosen_site": dispatch_rec.chosen_site,
                    "final_site": dispatch_rec.final_site,
                    "reason": dispatch_rec.reason,
                    "attempts": dispatch_rec.attempts,
                    "total_ms": dispatch_rec.total_ms,
                    "on_time": dispatch_rec.on_time,
                    "decision_overhead_ms": decision_overhead_ms,
                    "result": dispatch_rec.result,
                }
            records.append(rec)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="normal")
    parser.add_argument("--policies", nargs="+", default=list(POLICIES), choices=list(POLICIES))
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--no-warmup", action="store_true")
    parser.add_argument("--offline-from", type=int)
    parser.add_argument("--recover-at", type=int)
    args = parser.parse_args()

    out_path = args.out or (ROOT / "results" / f"{args.scenario}.jsonl")
    records = run_scenario(
        scenario=args.scenario,
        policies=args.policies,
        count=args.count,
        seed=args.seed,
        data_dir=args.data_dir,
        out_path=out_path,
        warmup=not args.no_warmup,
        simulate_offline_at=args.offline_from,
        recover_at=args.recover_at,
    )
    print(f"Wrote {len(records)} records to {out_path}")


if __name__ == "__main__":
    main()
