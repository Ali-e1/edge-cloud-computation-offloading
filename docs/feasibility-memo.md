# Feasibility memo

**5 December 2026 · Ali & Hira (Distributed Systems Exam)**

## 1. Current lab baseline (verified Dec 2026)

We audited the active **ProSoDiAC** and **MDSLab** repositories so our project builds on current work rather than legacy setups:

| Repository | Last updated | What it provides | Gap & scope boundary for our exam |
| --- | --- | --- | --- |
| [ProSoDiAC/deviceless-faas](https://github.com/ProSoDiAC/deviceless-faas) (`4f4ce51`) | Aug 2026 (code Jul 2025) | Official *Toward Deviceless Paradigm* (SmartComp 2026) repo: RabbitMQ → Nuclio (`fn1.go`) → board `server.js` → `nuctl deploy`, with synthetic `O(n)`/`O(n²)`/`O(n³)` benchmarks and a Nuclio vs. TinyFaaS evaluation. | Deployment-time orchestration and synthetic loops only; no per-request offloading, no real ML inference, no offline autonomy. |
| [fabiooraziomirto/S4T_FaaS](https://github.com/fabiooraziomirto/S4T_FaaS) (`298bcdb`) | Oct 2025 | HMAC-SHA256 deployment path: `load-balancer.py` picks the first healthy node (`GET /health == 200`) for `/deploy` and `/deploy-github` → `edge-server.js` → `lr-server.js` → `nuctl deploy`. | Selects nodes only at **deploy time** (first-healthy); no per-request latency/load routing or failover. |
| [ProSoDiAC/stack4things-demo-lab](https://github.com/ProSoDiAC/stack4things-demo-lab) (`535aa0b`) | Oct 2026 | Reproducible 20-container Stack4Things/IoTronic stack (~8 GB RAM) with 6 virtual Lightning-Rod boards (`./lab up && ./lab bootstrap`). | Intentionally out of scope for a 16 GB single-laptop benchmark; our exam focuses on the data plane downstream of `nuctl deploy`. |
| [MDSLab/distributed_project](https://github.com/MDSLab/distributed_project) (`3cf5a6b`) | Nov 2026 | UniME Distributed Systems exam reference running local `Kind` clusters + Liqo for pod offloading and fault experiments. | Precedent for single-laptop multi-tier container emulation (confirming 3-site acceptance with course staff). |

## 2. Architecture (single-laptop emulation, zero special hardware)

The entire stack runs reproducibly on a laptop via **Docker (+ WSL2 on Windows)**:

1. **Three resource-isolated tiers on one laptop:**
   - **Device:** CPU-capped container (`0.20 CPU` via `cpu_period=10000` / `cpu_quota=2000` so short requests cannot bypass Linux's default 100 ms CFS window; `512 MB RAM`, pinned 1 ONNX thread) executing `app/workload.py` locally and hosting the adaptive dispatcher.
   - **Edge** runs the portable Nuclio processor in Compose with two CPUs and one worker behind Toxiproxy.
   - **Cloud:** **Nuclio** (`4.0 CPUs`, multiple workers) behind **Toxiproxy** (higher RTT + upload bandwidth cap).
   - The monitored stack routes invocations and health checks through the same site link. Timings and behavior on other hosts still require separate validation.
2. **Real ML payload over HTTP:** CPU-only **quantized MobileNetV2 (ONNX Runtime)** baked into worker images; test images stay on the device and are sent as **encoded JPEG/PNG bytes** across at least two payload sizes (plus a small echo RTT baseline and a cheap statistical control) so transfer cost is measured honestly. If local beats remote in a given regime, we report it directly.
3. **Planned per-request routing, safe fallback & offline autonomy:** EWMA latency + aggregate worker load via a uniform `/health` sidecar, one monotonic-deadline retry that **falls back directly to the local device on remote transport failure/timeout** (so stale cloud health cannot waste both attempts during a total cut), and per-site circuit breakers for uninterrupted local execution while severed plus automatic recovery on reconnect.
4. **Control-plane vs. data-plane Stack4Things boundary:** Stack4Things (`deviceless-faas` / `S4T_FaaS`) handles control-plane deployment (`nuctl deploy`), whereas our dispatcher handles the data-plane problem downstream across deployed Nuclio endpoints. Full Stack4Things (`stack4things-demo-lab`) stays out of exam scope; if time permits after the minimum passes, we can optionally test deploying one worker via `S4T_FaaS`’s lightweight standalone Flask/Node HMAC `/deploy` bridge (~150 MB RAM, no Keystone/MariaDB stack).
5. **Deferred runtime comparison.** Once adaptive routing and failover meet the course minimum, compare the same inference workload and resource limits on Nuclio and OpenFaaS CE. Keep separate measurements of deployment, cold and warm invocations.
6. **Model-based energy sensitivity (optional extension, post-minimum):** Once the exam minimum passes, we can add a sensitivity estimate of device Joules/request derived from local compute time and upload transfer time (`payload_bytes / configured_bandwidth`) using cited board and Wi-Fi power figures.

## 3. Paired pilot on 10 December 2026

Ali's Windows laptop ran Linux x86-64 containers in Docker Desktop with 8 logical CPUs available to Docker. The device had 512 MiB of memory and one inference thread. The two-CPU edge ran one Nuclio worker with two inference threads. The pilot used the direct Toxiproxy-to-Nuclio path. The three-tier load gateway is measured separately.

The original profile gave the device 50 ms of CPU per 100 ms period, with 20 ms downstream delay and 1,024 KB/s upload. After an earlier exploratory run favored local inference, the calibrated profile used 2 ms per 10 ms, 5 ms downstream and 5,120 KB/s upload. These are two joint scenarios. CPU and network effects cannot be separated from this comparison.

[Raw pairs](../results/pilot.jsonl) cover 30 sources at two JPEG sizes, two tasks and two trials per profile. After warm-up, each encoding runs once device-first and once edge-first, in a fixed shuffled sequence. Each pair uses the same bytes and request ID. Each image trial has one 256-byte echo shared between its two tasks. Median echo RTT was 24.63 ms originally and 9.42 ms after calibration.

| Profile | Workload | Size | Device median (ms) | Edge median (ms) | Faster on edge |
| --- | --- | --- | ---: | ---: | ---: |
| Original | Classifier | Small | 7.47 | 44.61 | 0/60 |
| Original | Classifier | Large | 41.41 | 534.30 | 0/60 |
| Original | Statistics | Small | 1.06 | 41.38 | 0/60 |
| Original | Statistics | Large | 25.23 | 521.84 | 0/60 |
| Calibrated | Classifier | Small | 18.24 | 17.35 | 25/60 |
| Calibrated | Classifier | Large | 195.78 | 140.02 | 46/60 |
| Calibrated | Statistics | Small | 1.06 | 13.53 | 0/60 |
| Calibrated | Statistics | Large | 111.64 | 133.31 | 28/60 |

For large inputs under calibration, the median paired classification saving was 38.81 ms. For small inputs, the median pair favored the device by 3.46 ms even though the edge's separate median was lower. Pairwise wins and separate medians answer different questions. Input resolution changes alongside encoded bytes, so decode and resize costs also change. The full-resolution statistics control can be expensive on large inputs.

Device-side timers exclude disk reads. The remote timer includes request construction, upload, processing, response parsing, identity and result checks. For statistics, the final comparison of the two outputs happens after both timers stop. Worker classification time measures the ONNX call only. The device process peaked at approximately 125 MiB across the recorded profiles. These warm pilot measurements make no claim about deadlines or adaptive policy performance.

A separate run from a clean Git index export reproduced all 480 pair keys, site orders, byte counts, labels, confidences and recorded brightness values. Timings varied. The repeat recorded 52/60 large and 24/60 small classification wins on the calibrated edge, and no edge wins under the original configuration. The table above uses only the first saved trace. The temporary repeat was used as a reproduction check.

## 4. Three-tier check on 10 December 2026

The [monitored Compose overlay](../deploy/tiers.yaml) runs one edge worker and two cloud workers. The cloud has four CPUs with two inference threads per worker. Its added 45 ms downstream delay and 2,560 KB/s upload limit model a more distant site. Each gateway reads cgroup v2 CPU usage and counts forwarded requests, including those waiting for Nuclio.

All 60 encoded inputs matched their frozen predictions on all three sites. In the [load check](../results/tier-check.json), each site completed 48 requests from eight concurrent clients. Peak outstanding requests reached eight at both sites and returned to zero. This demonstrates observable load. It does not evaluate routing or failover.
