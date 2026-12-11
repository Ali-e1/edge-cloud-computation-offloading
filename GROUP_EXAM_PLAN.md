# Group exam plan

**Research question.** Under which combinations of payload size, worker load, and network conditions does per-request computation offloading across device, edge, and cloud outperform fixed-site execution—while keeping the device operational during edge failures and complete disconnection?

Built to satisfy the [course brief](README.md) as a **single-laptop emulation** (`Docker + Nuclio + Toxiproxy`, no physical hardware required) targeting tag `exam-v1`.

**Team split.** Ali leads infrastructure and runtime, including Docker/Nuclio packaging, Toxiproxy link settings and faults, aggregate load telemetry, and the OpenFaaS CE comparison. Hira leads the workload and dispatcher, including ONNX MobileNetV2 inference, the encoded image dataset, adaptive routing and failover, the offline policy, the experiment runner, and plots. Both run the fault demos, inspect raw traces, and reproduce the full pipeline on their own laptops from a clean checkout.

| Milestone | Codex parts | Deliverable |
| --- | --- | --- |
| 1. Workload & pilot | 01 | Shared CPU ONNX MobileNetV2 function, frozen encoded images, echo RTT + cheap control pilot |
| 2. 3-tier laptop emulation | 02 | Reproducible Docker + Nuclio + Toxiproxy stack (device/edge/cloud) with `/health` load telemetry and parity tests |
| 3. Adaptive dispatcher | 03 | EWMA latency + load placement, monotonic-deadline safe fallback, circuit breaker + offline autonomy |
| 4. Core experiments & plots | 04 | Automated runner for all 4 experiments (`normal`, `overload`, `edge-failure`, `offline-recovery`), summary CSVs, and figures |
| 5. Runtime comparison | 05 | After the exam minimum, smoke-test OpenFaaS and run a single-host Nuclio vs. OpenFaaS CE (`Kind` + local registry) benchmark on identical ONNX image & resource caps |
| 6. Paper, demo & `exam-v1` | 06–07 | Architecture doc, optional post-minimum energy sensitivity estimate, clean checkout check on both laptops, 4–6 page paper, and 7–8 min live demo |

## 1. Shared workload & crossover pilot

Implement one shared Python module (`app/workload.py`) running **CPU-only quantized MobileNetV2 via `onnxruntime`** with fixed model input dimensions, pinned `intra_op_num_threads` per tier, and deterministic preprocessing. Bake the model and dependencies into the worker images; keep ~30 licensed, non-personal test images on the device and transmit **actual encoded bytes** (covering at least two payload sizes) over HTTP.

In the initial pilot, record: (a) a small echo round trip, (b) a cheap statistical control, and (c) MobileNetV2 under constrained device vs. edge CPU/RTT/bandwidth limits, timed end-to-end through validated prediction receipt. Report honestly where edge wins and where local wins.

## 2. Reproducible 3-tier laptop emulation

Run the three-tier setup with Docker Compose, Nuclio's portable processor and Toxiproxy.

- **Device tier:** Resource-capped container (`0.20 CPU` via `cpu_period=10000` / `cpu_quota=2000` to prevent 100 ms CFS burst bypass on short inferences, `512 MB RAM`, pinned 1 ONNX thread) executing `app/workload.py` locally and hosting the dispatcher.
- **Edge tier:** Nuclio portable processor with one worker (`2.0 CPUs`, pre-baked `python:3.11-slim` + `onnxruntime` base image) behind **Toxiproxy** (configured baseline RTT + upload bandwidth limit).
- **Cloud tier:** Nuclio function container (`4.0 CPUs`, multiple workers) behind **Toxiproxy** (higher RTT + upload bandwidth limit).
- **Health and load.** The monitored Compose overlay puts a gateway in each Nuclio container. Requests and health probes use the same site link. A gateway counts requests outstanding across all workers, reports configured worker capacity and samples cgroup CPU usage.

Every invocation carries a `request_id` and encoded image bytes; every reply returns `request_id`, `site_id`, `workload_version`, predicted label/confidence, and worker execution time. Verify identical predictions across all three tiers before running experiments.

## 3. Adaptive dispatcher, safe failover & offline autonomy

Measure all client-side timings with `time.monotonic()`.

- **Latency + load placement:** Maintain EWMA latency keyed by `(site_id, payload_class)` (`small` vs. `large`) and short-TTL cached `/health` observations. Exclude unhealthy, stale, or saturated remote sites (`active / capacity` or CPU above threshold) and select the lowest predicted end-to-end latency, defaulting to `device`. Log decision time, load, EWMA latency, and selection reason per request.
- **Deadline-bounded safe failover:** Start one absolute deadline per request covering decision, attempts, and validation, always reserving measured local execution time for fallback. If `remaining <= local_fallback_budget`, execute locally immediately; otherwise cap the first remote attempt at `min(remote_timeout, remaining - local_fallback_budget)`.
  - On **remote transport failure or timeout**, fall back directly to **`device`** (guaranteed reachable, avoiding wasting the retry on a dead cloud link when cached health is stale during a total cut).
  - On **edge-local rejection** (e.g., HTTP 503 overload while connectivity is intact), retry once on `cloud` if reachable within budget, else `device`.
  - Reuse the same `request_id`, allow at most two attempts total, accept one validated result, and log late/duplicate replies.
- **Autonomous offline operation (connection severed):** Track per-site failures with a **circuit breaker** (open → bounded backoff → half-open recovery probe over the Toxiproxy path). When **both** edge and cloud become unreachable, the device immediately serves requests locally without burning deadline budget on dead probes, and automatically resumes offloading once a recovery probe succeeds.

## 4. Core experiments

Replay the same frozen image sequence across **always-device**, **always-edge**, **always-cloud**, and **adaptive** with identical deadlines and seed across four scenarios:

| Experiment | How it runs on a laptop | What it proves |
| --- | --- | --- |
| **1. Normal load & cold/warm** | All 4 policies under baseline RTT + upload bandwidth; separately time fresh restart (cold start + model load) vs. warm calls and small vs. large payloads. | Where edge beats device/cloud and where local wins (tiny control, cold start, or high upload cost). |
| **2. Edge saturation** | Drive real concurrent requests against the edge worker while replaying all 4 policies. | Adaptive routing detects rising edge load/latency and shifts work away, beating `always-edge`. |
| **3. Edge failure (crash & silent drop)** | (a) Edge logs receipt of a target `request_id` (with a fault-test-only hold or Toxiproxy reply delay so the crash window is deterministic) before external `docker kill` terminates the container; (b) Toxiproxy `timeout` toxic withholds edge replies past the attempt cap. | Single-ID on-time recovery (`in-flight-failure.json`) on hard crash, plus exact timeout and fallback budget behavior under silent blackhole drops. |
| **4. Connection severed & restored** | Toxiproxy disables **both** edge and cloud links mid-stream for a sustained offline window, then re-enables both. | Separately reports: (i) first request caught by the cut, (ii) steady-state local completions while severed, and (iii) recovery time to resume offloading after reconnect. |

**Metrics reported:**
- **Correct completion rate:** Validated unique `request_id`s / total issued.
- **On-time completion rate:** Validated before deadline / total issued (failures and timeouts remain in the denominator).
- **Median & p95 end-to-end latency:** Device start to validated output across completed requests (record laptop specs).
- **Routing & recovery:** Site split, retries, decision overhead, first-cut request outcome, offline steady-state local rate, and time to resume offloading after reconnect.

## 5. Focused runtime comparison (Nuclio vs. OpenFaaS CE)

Start this comparison after measured latency/load placement and edge-stop recovery are working.

Run a compact single-host comparison between **Nuclio (`--platform local`)** and **OpenFaaS CE on `Kind` with a local Docker registry** (required because OpenFaaS CE uses `imagePullPolicy: Always`). Share the exact same ONNX model, preprocessing, dependencies, and container CPU/RAM limits, differing only in a thin handler per runtime. Measure four numbers on the same laptop: **idle/active RAM**, **deploy-to-ready time**, **cold start**, and **warm median/p95 latency**—positioned specifically for our constrained offloading workload (acknowledging existing general Nuclio vs. OpenFaaS image-processing benchmarks).

## 6. Post-minimum extensions, paper & `exam-v1`

- **Optional extensions (only after Milestones 1–4 pass):**
  - *Device energy sensitivity estimate:* Compute model-based Joules/request from measured local CPU time and upload transfer time (`payload_bytes / configured_bandwidth`) with cited board and Wi-Fi power constants.
  - *Lightweight `S4T_FaaS` deploy bridge (optional):* Deploy one Nuclio worker via `fabiooraziomirto/S4T_FaaS`’s standalone Flask/Node HMAC `/deploy` path (~150 MB RAM, no Keystone/MariaDB stack) to show direct drop-in compatibility. Full 20-container Stack4Things (`stack4things-demo-lab`) stays out of exam scope.
- **Repository (`exam-v1`):** Clean `README.md` with one-command setup, single-request demo, fault/offline demo, and table/plot regeneration. Reproducibility check: both Ali and Hira regenerate **identical** `summary.csv` tables from the same raw JSONL traces, and verify identical predictions, accounting invariants, and fault/offline behaviors on fresh live runs on each laptop (reporting cross-laptop latency variance).
- **Research paper (4–6 pages):** Abstract, Introduction, Related Work (positioning against *Toward Deviceless Paradigm*, `S4T_FaaS`, `MDSLab/distributed_project`, and prior Nuclio/OpenFaaS comparisons), Method, Experiments & Results (including negative cases), Limitations & Ethical Considerations, References, licences, teammate contributions, and a concise AI disclosure (Codex and AGY, naming what each assisted with).
- **10-minute oral demo (7–8 min live core + buffer):** 1.5 min architecture & parity → 1.5 min normal + saturated offloading → 2.5 min live `docker kill` failover + full disconnect/reconnect local autonomy → 1.5 min table/plot regeneration & Nuclio vs. OpenFaaS takeaways → Q&A.

### Target layout at `exam-v1`

```text
README.md              Setup, emulation specs, and one-command demo & plot reproduction
docker-compose.yml     Single-laptop 3-tier stack (device, Nuclio/edge, Nuclio/cloud, Toxiproxy, telemetry)
app/                   workload.py, nuclio_handler.py, openfaas_handler.py, dispatcher.py, energy.py
deploy/                Pre-baked ONNX base Dockerfile, Nuclio function.yaml, OpenFaaS Kind+registry config
config/                topology.json (endpoints, RTTs, upload bandwidths, ONNX threads, load thresholds, deadlines)
data/                  ~30 frozen non-personal images (two payload tiers), known_answers.json, licences
tests/                 test_workload.py, test_parity.py, test_dispatcher.py
experiments/           run_experiments.py, faults.py, runtime_bench.py, summarize.py (CSV + plots)
results/               Raw JSONL traces, in-flight-failure.json, offline-recovery.jsonl, summary CSVs, PNG figures
docs/                  feasibility-memo.md, architecture.md, runtime-comparison.md, exam-paper/
```
