# Codex exam plan

Builds [GROUP_EXAM_PLAN.md](GROUP_EXAM_PLAN.md) in **7 cohesive, single-laptop parts** (no physical hardware required). Each part ends with a concrete verification command and updates the checkpoint log.

**Session prompt:**

> Open `CODEX_EXAM_PLAN.md`, read the checkpoint log, and resume the active part or start the next ready part. Reuse working code, run the verification check, update the checkpoint log with command, result, evidence path, and next action, then stop after one part.

## Checkpoint log

States: `active`, `verified`, or `waiting`. Only mark a part `verified` once code, tests, or timings have actually executed locally.

| Part | State | Command or check performed | Observed result | Evidence | Next action |
| --- | --- | --- | --- | --- | --- |
| 01 | verified | Pinned Docker tests, 60-image edge smoke test and `python deploy/run_pilot.py` | 80 tests passed. All 480 warm pairs validated and outputs reproduced from a clean Git export on Ali's laptop. | [Trace](results/pilot.jsonl) and [method](docs/feasibility-memo.md#3-paired-pilot-on-10-december-2026) | Recheck native Mac outputs and course data suitability before submission. |
| 02 | verified | Pinned Docker tests and [three-tier checks](README.md#check-all-three-tiers) on Ali's laptop | 82 tests passed from a clean clone. All 60 inputs matched at each tier. Both remote sites reached capacity and returned to idle. The routing settings are frozen. | [Load evidence](results/tier-check.json), [fault run](results/fault-controls.json) and [routing settings](config/topology.json) | Hira can start Part 03 against this branch. |

**11 December 2026 · Infrastructure handoff.** Ali's scripted client exercised a real edge crash after the worker logged receipt. The device validated the same request ID in 425.75 ms against its original 1,000 ms deadline. A clean-clone repeat completed in 411.89 ms. In both runs, three local predictions passed during a two-link cut and both remotes returned valid predictions after reconnect. The [fault command](README.md#reproduce-the-infrastructure-fault-checks) reproduces these conditions. Hira owns automatic placement, retry and circuit-breaker recovery in Part 03. Both teammates can then run the same faults against the dispatcher in Part 04.

**6 December 2026 · Part 01 infrastructure checkpoint.** Recreated the local network and containers with `docker compose up --build -d`. The two-CPU Nuclio worker passed its proxied health and binary echo checks. The startup check verified a 256-byte payload and its request ID in 23.77 ms. A separate Windows host request verified the SHA-256 of a generated 647-byte JPEG through the same proxy. The configured link added 20 ms of downstream delay and capped upload at 1,024 KB/s. These were transport-only checks.

**8 December 2026 · Part 01 ML integration & CPU/link calibration.** Integrated Hira's merged `app/workload.py` + `mobilenetv2-12-int8.onnx` into a multi-stage `deploy/Dockerfile.base` (`workload-base` for `device`, `nuclio-worker` for `edge`), added `POST /classify` to `app/nuclio_handler.py`, and benchmarked `device` vs. `edge` on Ryzen 5 7640HS. Empirical sweep showed the initial `0.5 CPU` (default 100 ms CFS window) + `20 ms / 1,024 KB/s` link never crossed over (local finished in `5.5 ms` / `46.0 ms` spaced vs. `43.0 ms` / `400.9 ms` edge). Recalibrated `device` to `0.20 CPU` with a 10 ms CFS period (`cpu_period=10000`, `cpu_quota=2000`) and `edge` link to a local Wi-Fi baseline (`5 ms` delay, `5,120 KB/s` upload). Paired 12-trial runs from inside `device` confirmed `0.0` confidence diff parity and clean offloading gains (`small/cat.jpg`: `21.3 ms` device vs. `18.2 ms` edge; `large/cat.jpg`: `237.9 ms` device vs. `122.1 ms` edge, p95 `439.1 ms` vs. `147.7 ms`). Part 01 remains active pending Hira's ~30-image dataset, cheap statistical control, and `results/pilot.jsonl` run. [Run the local check](README.md#run-the-local-edge-pilot)

**10 December 2026 · Workload and infrastructure.** PRs #2 and #3 merged. The original PR #3 manifest differed from pinned Linux inference on 24 labels and 60 confidence scores. Native x86-64 and emulated ARM64 Linux agreed on every label. See [the retained references and exact checks](data/README.md#reproducible-reference-outputs). The original JPEGs remain unchanged. The two-tier pilot includes both the original and calibrated regimes. The monitored three-tier overlay is operational. The OpenFaaS smoke check moves to Part 05, after the minimum routing and failure requirements.

## Parts

### 01 · Shared ML workload, frozen images & end-to-end Nuclio pilot

Implement `app/workload.py` using CPU-only `onnxruntime` + quantized MobileNetV2 with fixed input dimensions, configurable `intra_op_num_threads`, explicit `workload_version`, and strict validation. Keep ~30 licensed, non-personal images (two payload classes: `small` and `large`) on the device under `data/` with `data/known_answers.json` and `data/README.md`. Build the minimal reusable worker stack (`deploy/Dockerfile.base`, `deploy/function.yaml`, and `app/nuclio_handler.py`), then pilot sending **real encoded image bytes** (plus a small echo RTT and a cheap statistical control) through the constrained device (`0.20 CPU` via `cpu_period=10000` / `cpu_quota=2000`, avoiding 100 ms CFS burst bypass) and one Nuclio edge worker with configured delay and upload bandwidth (`5 ms`, `5,120 KB/s`).

**Verify:** `python -m pytest -q tests/test_workload.py` passes known-answer, determinism, and malformed-input checks; a single pilot command reproduces `results/pilot.jsonl` from a clean checkout with validated replies, payload bytes, ONNX thread counts, echo RTT, and raw timing rows (recorded in [docs/feasibility-memo.md](docs/feasibility-memo.md)).

### 02 · Full 3-tier laptop emulation (Docker + Nuclio + Toxiproxy)

Expand the Part 01 base stack into the complete single-laptop 3-tier topology:
- `docker-compose.yml` launching CPU-capped `device` (`0.20 CPU` via `cpu_period=10000` / `cpu_quota=2000`, pinned 1 ONNX thread), `edge` (`2.0 CPU`), and `cloud` (`4.0 CPU`, multiple workers), **Toxiproxy** (RTT + upload bandwidth on both invocations **and** `/health`), and a uniform `/health` load sidecar (verify Nuclio's actual Prometheus metrics listener or expose aggregate `active_requests`, `capacity`, and `cpu_pct` directly and confirm it rises under concurrent load).
- `config/topology.json` storing endpoints, RTTs, upload bandwidths, ONNX thread counts, load thresholds, and pre-declared deadlines.
- Keep OpenFaaS work in Part 05 so that the core offloading and failover experiments take priority.

**Verify:** Run the pinned tests and the [three-tier check](README.md#check-all-three-tiers) from a clean checkout. Each site must return the expected identity, version and predictions. Both remote sites must expose load that rises under concurrency and returns to idle.

### 03 · Adaptive dispatcher, safe failover & offline autonomy

Implement `app/dispatcher.py`:
- Monotonic-clock (`time.monotonic`) EWMA latency keyed by **`(site_id, payload_class)`** (`small` vs. `large`) and TTL-cached `/health` checks routed through Toxiproxy.
- Placement excluding unhealthy, stale, or saturated remotes (`active/capacity` or CPU above threshold) and selecting lowest predicted latency (fallback: `device`).
- Single absolute deadline reserving measured local fallback time (`attempt_1_cap = min(remote_timeout, remaining - local_fallback_budget)`). If `remaining <= local_fallback_budget`, start locally immediately. On **remote transport failure or timeout**, fall back directly to **`device`** so stale cloud health cannot consume both attempts during a total cut; on edge-local HTTP 503 overload, retry `cloud` if within budget, else `device`. Reuse `request_id`, cap at 2 attempts, accept one validated result.
- Per-site **circuit breakers** (open → bounded backoff → half-open recovery probe) so total disconnection serves requests locally with zero probe stalls and resumes offloading automatically on reconnect.

**Verify:** `python -m pytest -q tests/test_dispatcher.py` with controlled clocks covers normal/saturated placement across both payload classes, immediate local start when remaining budget is below fallback reserve, transport-failure direct local fallback (even with stale cloud health), 503 cloud retry, late-reply handling, full disconnection (first cut request + steady-state local completions), and reconnect recovery.

### 04 · Experiment suite, fault drivers & plots

Implement `experiments/run_experiments.py`, `experiments/faults.py`, and `experiments/summarize.py` across all 4 policies (`always-device`, `always-edge`, `always-cloud`, `adaptive`) for the 4 experiments:
1. **Normal load + cold/warm timing** across two payload sizes (`results/normal.jsonl`).
2. **Edge saturation** under concurrent load (`results/edge-overload.jsonl`).
3. **Edge failure:** non-blocking edge `accepted` log + external `docker kill` (`results/in-flight-failure.json`) and Toxiproxy `timeout` blackhole (`results/no-reply.jsonl`).
4. **Full connection severance & reconnect:** Toxiproxy disables both edge and cloud mid-stream, sustains local execution, then re-enables both (`results/offline-recovery.jsonl`).

Generate `results/summary.csv` and PNG charts (latency distribution, on-time completion rate, offline timeline).

**Verify:** Run the suite and `python -m experiments.summarize`; confirm `on_time + late_correct + failed == total_issued` for every policy, `in-flight-failure.json` traces same-ID on-time local recovery after edge receipt + kill, and `offline-recovery.jsonl` reports first affected request, steady-state local completions, and recovery time separately.

### 05 · Focused runtime comparison (Nuclio vs. OpenFaaS CE)

Once the exam minimum is demonstrated, first smoke-test a single OpenFaaS CE invocation on Kind with a local registry. Stop the Nuclio stack for that test.

Package `app/openfaas_handler.py` sharing the exact same ONNX model, preprocessing, dependencies, and container CPU/RAM limits as Nuclio, deployed on **OpenFaaS CE (`Kind` + local registry)**. Run Nuclio and OpenFaaS **one at a time** on the same laptop via `experiments/runtime_bench.py` to measure idle/active RAM, deploy-to-ready time, cold start, and warm median/p95 latency. Document commands and scoped conclusions in `docs/runtime-comparison.md` and `results/runtime-comparison.csv`.

**Verify:** Both runtimes return exact `data/known_answers.json` predictions under identical resource caps, and `results/runtime-comparison.csv` records all four metrics cleanly.

### 06 · Architecture docs & post-minimum extensions

Write `docs/architecture.md` with system diagrams (request flow, Toxiproxy fault topology, circuit-breaker states) and the explicit **control-plane vs. data-plane interface** showing how our dispatcher plugs downstream of `ProSoDiAC/deviceless-faas` and `fabiooraziomirto/S4T_FaaS` (`nuctl deploy`). Once Parts 01–05 pass, optionally add:
- `app/energy.py`: model-based device energy sensitivity estimate (using local compute time + `payload_bytes / configured_bandwidth` with cited board/Wi-Fi power figures).
- Lightweight `S4T_FaaS` deploy bridge check: deploying one Nuclio worker through `fabiooraziomirto/S4T_FaaS`’s standalone Flask/Node HMAC `/deploy` path (~150 MB RAM, no Keystone/MariaDB stack).

**Verify:** Every documented command matches repo files; if `app/energy.py` is included, unit tests verify sensitivity bounds and formulas.

### 07 · Clean reproduction, 4–6 page paper & `exam-v1` release

Update `README.md` with one-command setup, laptop specs tested, single-request demo, fault/offline demo, and table/plot regeneration. Finalize the 4–6 page research paper (Abstract, Introduction, Related Work, Method, Experiments & Results including negative cases, Limitations & Ethics, References, licences, teammate contributions, and concise Codex/AGY disclosure) and 7–8 minute live demo script.

**Verify:** Both Ali and Hira regenerate **identical** `summary.csv` tables from the same raw JSONL traces on a clean checkout, and verify identical predictions, accounting invariants, and fault/offline behaviors on fresh live runs (recording cross-laptop latency variance); tag `exam-v1`.
