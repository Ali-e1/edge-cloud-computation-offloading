# Feasibility memo

**5–11 December 2026 · Ali & Hira (Distributed Systems Exam)**

## 1. Current lab baseline (verified Dec 2026)

We audited the active **ProSoDiAC** and **MDSLab** repositories so our project builds on current work rather than legacy setups:

| Repository | Last updated | What it provides | Gap & scope boundary for our exam |
| --- | --- | --- | --- |
| [ProSoDiAC/deviceless-faas](https://github.com/ProSoDiAC/deviceless-faas) (`4f4ce51`) | Aug 2026 (code Jul 2025) | Official *Toward Deviceless Paradigm* (SmartComp 2026) repo: RabbitMQ → Nuclio (`fn1.go`) → board `server.js` → `nuctl deploy`, with synthetic `O(n)`/`O(n²)`/`O(n³)` benchmarks and a Nuclio vs. TinyFaaS evaluation. | Deployment-time orchestration and synthetic loops only; no per-request offloading, no real ML inference, no offline autonomy. |
| [fabiooraziomirto/S4T_FaaS](https://github.com/fabiooraziomirto/S4T_FaaS) (`298bcdb`) | Oct 2025 | HMAC-SHA256 deployment path: `load-balancer.py` picks the first healthy node (`GET /health == 200`) for `/deploy` and `/deploy-github` → `edge-server.js` → `lr-server.js` → `nuctl deploy`. | Selects nodes only at **deploy time** (first-healthy); no per-request latency/load routing or failover. |
| [ProSoDiAC/stack4things-demo-lab](https://github.com/ProSoDiAC/stack4things-demo-lab) (`535aa0b`) | Oct 2026 | Reproducible 20-container Stack4Things/IoTronic stack (~8 GB RAM) with 6 virtual Lightning-Rod boards (`./lab up && ./lab bootstrap`). | Intentionally out of scope for a 16 GB single-laptop benchmark; our exam focuses on the data plane downstream of `nuctl deploy`. |
| [MDSLab/distributed_project](https://github.com/MDSLab/distributed_project) (`3cf5a6b`) | Nov 2026 | UniME Distributed Systems exam reference running local `Kind` clusters + Liqo for pod offloading and fault experiments. | Precedent for single-laptop multi-tier container emulation (confirming 3-site acceptance with course staff). |

## 2. Calibration history

The lab systems above choose a site at function deployment. This project measures the later decision of where to execute each request. The [group plan](../GROUP_EXAM_PLAN.md) defines the topology, dispatcher and optional deployment bridge. The standalone `S4T_FaaS` bridge was estimated at about 150 MB without Keystone or MariaDB. Acceptance of the three-site laptop emulation remains a question for course staff.

On 6 December the proxied edge check echoed 256 bytes with the correct request ID in 23.77 ms. A separate Windows host request verified the SHA-256 of a 647-byte JPEG. These checks exercised transport.

On 8 December, spaced classification calls on Ali’s Ryzen 5 7640HS favored local inference under the original profile. Small/large timings were 5.5/46.0 ms locally and 43.0/400.9 ms at the edge. The shorter CPU quota period limited bursts on short inferences. We also reduced link delay and raised upload bandwidth to model local Wi-Fi. With those changes, a 12-trial check of the cat images gave small/large timings of 21.3/237.9 ms locally and 18.2/122.1 ms at the edge. Large-image p95 was 439.1 ms locally and 147.7 ms at the edge, with zero observed confidence difference. The full-corpus results below use both profiles.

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

At the Part 01 checkpoint, 80 pinned tests passed. The [reference-output notes](../data/README.md#reproducible-reference-outputs) document the differences from the original PR #3 manifest. A separate run from a clean Git index export reproduced all 480 pair keys, site orders, byte counts, labels, confidences and recorded brightness values. Timings varied. The repeat recorded 52/60 large and 24/60 small classification wins on the calibrated edge, and no edge wins under the original configuration. The table above uses only the first saved trace. The temporary repeat was used as a reproduction check.

### Warm local fallback reserves

The nearest-rank p95 of calibrated warm device classification was 26.97 ms for small images and 341.78 ms for large ones (57th of 60 sorted observations in each class). Adding 25% and rounding up to the next 10 ms gave local reserves of **40 ms** and **430 ms**. Part 04 will measure cold startup separately. The shared **1,000 ms** request deadline and **600 ms** first-remote-attempt ceiling are experimental settings. A remote is saturated when outstanding requests reach worker capacity or CPU reaches 90% of quota. [Frozen routing settings](../config/topology.json)

## 4. Three-tier check on 10 December 2026

The [monitored Compose overlay](../deploy/tiers.yaml) runs one edge worker and two cloud workers. The cloud has four CPUs with two inference threads per worker. Its added 45 ms downstream delay and 2,560 KB/s upload limit model a more distant site. Each gateway reads cgroup v2 CPU usage and counts forwarded requests, including those waiting for Nuclio.

All 60 encoded inputs matched their frozen predictions on all three sites. In the [load check](../results/tier-check.json), each site completed 48 requests from eight concurrent clients. Peak outstanding requests reached eight at both sites and returned to zero. This demonstrates observable load. It does not evaluate routing or failover.

## 5. Scripted fault checks on 11 December 2026

All 82 pinned tests passed from a clean clone on Ali’s laptop. A scripted client sent one designated request to the edge. Once the worker logged receipt, the host killed it. The device validated the same request ID locally in **425.75 ms** against the original 1,000 ms deadline. A clean-clone repeat took **411.89 ms**. In each run, both health probes failed during a two-link cut, three local predictions passed, and both remotes returned valid predictions after reconnect. Automatic site selection and recovery still require the Part 03 dispatcher. [Recorded run](../results/fault-controls.json) · [Reproduction command](../README.md#reproduce-the-infrastructure-fault-checks)
