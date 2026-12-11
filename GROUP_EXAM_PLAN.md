# Group exam plan

**Research question.** Under which combinations of payload size, worker load, and network conditions does per-request computation offloading across device, edge, and cloud outperform fixed-site execution—while keeping the device operational during edge failures and complete disconnection?

The course minimum is to run the same task at three sites, place it using measured latency and load, and recover when the edge stops. We emulate device, edge and cloud on one laptop. [Course brief](README.md#assigned-project) · [Which part to work on next](CODEX_EXAM_PLAN.md)

**Team split.** Ali leads infrastructure and runtime, including Docker/Nuclio packaging, Toxiproxy link settings and faults, aggregate load telemetry, and the OpenFaaS CE comparison. Hira leads the workload and dispatcher, including ONNX MobileNetV2 inference, the encoded image dataset, adaptive routing and failover, the offline policy, the experiment runner, and plots. Both run the fault demos, inspect raw traces, and reproduce the full pipeline on their own laptops from a clean checkout.

## 1. Shared workload & crossover pilot

Use one CPU-only quantized MobileNetV2 model with fixed input dimensions, deterministic preprocessing and pinned ONNX Runtime thread counts. Keep about 30 licensed, non-personal source images on the device, each encoded in two sizes. Send real image bytes and time calls through validation of the response. Compare local and edge inference alongside a small echo and a full-resolution image-statistics control. Review the image contents against the course data rule before submission. [Dataset and references](data/README.md) · [Pilot method and results](docs/feasibility-memo.md#3-paired-pilot-on-10-december-2026)

## 2. Reproducible 3-tier laptop emulation

Docker Compose runs a constrained device (0.20 CPU, 512 MiB, one inference thread), a two-CPU Nuclio edge with one worker, and a four-CPU Nuclio cloud with two workers. Each remote has its own Toxiproxy link. Both inference and health checks pass through that link and the site's gateway. [Topology](config/topology.json) · [Three-tier check](README.md#check-all-three-tiers)

Every classification carries encoded bytes and a request ID. Validate the returned site, ID, workload version, label, confidence and payload size. Keep worker execution time separate from device-measured end-to-end time. On `/health`, `active_requests` counts work forwarded to Nuclio, including queued work. It excludes upload and downstream response delay. `capacity` is the worker count. `cpu_pct` samples the container every 250 ms relative to its CPU quota.

## 3. Adaptive dispatcher, safe failover & offline autonomy

Implement `app/dispatcher.py` on the device. Read the common deadline, remote timeout, reserves by image size and saturation thresholds from [topology.json](config/topology.json).

- Track end-to-end latency with a monotonic-clock EWMA for each `(site_id, payload_class)`. Cache proxied health with a short TTL. Exclude remotes with missing, stale or unhealthy readings, or whose active/capacity ratio or CPU reaches its threshold. Select the eligible site with the lowest predicted latency, defaulting to the device. Log the decision time, load, latency estimate and reason.
- Start one absolute deadline at request issue using `time.monotonic()`. If the remaining time is at or below the local reserve, start locally. Otherwise cap the first remote attempt at `min(remote_timeout, remaining - local_fallback_budget)`. The deadline covers the decision, attempts and result validation.
- After remote transport failure or timeout, go directly to the device, even with cached healthy cloud data. After an edge-local overload rejection (HTTP 503), retry once on a reachable cloud if time permits, otherwise use the device. Reuse the ID, allow at most two attempts, accept one validated result and log late or duplicate replies.
- Use one circuit breaker per remote with bounded backoff and half-open probes through the proxy. During a total cut, serve locally without stalling on dead probes. Resume offloading automatically after a successful recovery probe.

Use controlled clocks to test both payload classes, saturation, the reserve boundary, both failure paths, late replies, the first affected request, sustained offline service and reconnect.

## 4. Core experiments

Replay the same frozen sequence and seed under **always-device**, **always-edge**, **always-cloud** and **adaptive**. Use the same request deadline for every policy. Run the existing [scripted faults](README.md#reproduce-the-infrastructure-fault-checks) through the dispatcher for the automatic recovery experiments.

| Scenario | What to measure | Planned output under `results/` |
| --- | --- | --- |
| Normal | Compare fresh start and model load with warm end-to-end calls at both payload sizes. Warm the device model before the warm trials. | `normal.jsonl` |
| Edge saturation | Drive real concurrent edge work. Measure whether adaptive placement shifts work away and how it compares with always-edge. | `edge-overload.jsonl` |
| Edge crash and silent drop | Log receipt of the designated request and hold it while the host kills the edge. Verify on-time, same-ID local completion. Separately withhold replies with a Toxiproxy timeout and check the attempt cap and fallback reserve. | `in-flight-failure.json`, `no-reply.jsonl` |
| Disconnection and reconnect | Cut both links mid-stream, sustain local execution, then restore both. Record the first affected request, steady-state local completions and time to resume offloading. | `offline-recovery.jsonl` |

For each policy, verify `on_time + late_correct + failed == total_issued`. Divide both unique correct completions and on-time completions by all issued requests. Report median and p95 latency to validated receipt across completed requests, site split, retries and decision overhead. Record laptop specs. Generate `results/summary.csv` and PNG charts for latency distribution, on-time rate and the offline timeline using `experiments/run_experiments.py` and `experiments/summarize.py`.

## 5. Focused runtime comparison (Nuclio vs. OpenFaaS CE)

After measured placement and edge-stop recovery work, stop Nuclio and smoke-test one OpenFaaS CE invocation on Kind with a local registry for its `Always` image pull policy. Compare Nuclio (`--platform local`) and OpenFaaS CE one at a time on the same laptop. Share the ONNX model, preprocessing, dependencies and CPU/RAM limits through thin handlers. Check predictions against [the reference outputs](data/known_answers.json).

Use `app/openfaas_handler.py` and `experiments/runtime_bench.py` to measure idle/active RAM, deploy-to-ready time, cold start and warm median/p95 latency. Record commands and workload-specific conclusions in `docs/runtime-comparison.md` and measurements in `results/runtime-comparison.csv`.

## 6. Post-minimum extensions, paper & `exam-v1`

- **Architecture.** Document request flow, fault topology and circuit-breaker states in `docs/architecture.md`. Show where the dispatcher chooses a site per request after the lab control plane deploys a function. [Lab sources](docs/feasibility-memo.md#1-current-lab-baseline-verified-dec-2026)
- **Optional work after the minimum.** Part 06 can add a model-based device energy estimate in `app/energy.py` using local CPU time, upload time (`payload_bytes / configured_bandwidth`) and cited board/Wi-Fi power constants. Test formulas and sensitivity bounds. The optional deployment bridge uses the standalone `S4T_FaaS` Flask/Node HMAC `/deploy` path to deploy one Nuclio worker without the full Stack4Things stack.
- **Release.** Provide one-command setup, a single-request demo, fault/offline demo, table/plot regeneration and tested laptop specs. Both teammates regenerate identical `summary.csv` files from the same raw traces on clean checkouts. On fresh live runs, verify predictions, accounting and fault behavior, and record cross-laptop latency variation. Tag `exam-v1`.
- **Paper.** Write the 4–6 page paper in `docs/exam-paper/`. Cover the abstract, introduction, related work, method, results including negative cases, limitations, ethics and references. Position the work against *Toward Deviceless Paradigm*, `S4T_FaaS`, `MDSLab/distributed_project` and prior runtime comparisons. Credit licences, teammate contributions and the specific uses of Codex and AGY.
- **Demo.** In the ten-minute slot, budget 1.5 minutes for architecture and parity, 1.5 for normal and saturated routing, 2.5 for crash and disconnect/reconnect, and 1.5 for regenerated tables, plots and runtime findings. Leave the balance for transitions and questions.
