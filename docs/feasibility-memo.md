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
   - **Edge:** **Nuclio** (`nuctl deploy --platform local`, `2.0 CPUs`) behind **Toxiproxy** (configured RTT + upload bandwidth cap).
   - **Cloud:** **Nuclio** (`4.0 CPUs`, multiple workers) behind **Toxiproxy** (higher RTT + upload bandwidth cap).
   - Both invocations and `/health` checks traverse **Toxiproxy** so latency, upload bandwidth, silent blackhole timeouts, and full disconnections behave identically across Windows (WSL2), macOS, and Linux.
2. **Real ML payload over HTTP:** CPU-only **quantized MobileNetV2 (ONNX Runtime)** baked into worker images; test images stay on the device and are sent as **encoded JPEG/PNG bytes** across at least two payload sizes (plus a small echo RTT baseline and a cheap statistical control) so transfer cost is measured honestly. If local beats remote in a given regime, we report it directly.
3. **Per-request routing, safe fallback & offline autonomy:** EWMA latency + aggregate worker load via a uniform `/health` sidecar, one monotonic-deadline retry that **falls back directly to the local device on remote transport failure/timeout** (so stale cloud health cannot waste both attempts during a total cut), and per-site circuit breakers for uninterrupted local execution while severed plus automatic recovery on reconnect.
4. **Control-plane vs. data-plane Stack4Things boundary:** Stack4Things (`deviceless-faas` / `S4T_FaaS`) handles control-plane deployment (`nuctl deploy`), whereas our dispatcher handles the data-plane problem downstream across deployed Nuclio endpoints. Full Stack4Things (`stack4things-demo-lab`) stays out of exam scope; if time permits after the minimum passes, we can optionally test deploying one worker via `S4T_FaaS`’s lightweight standalone Flask/Node HMAC `/deploy` bridge (~150 MB RAM, no Keystone/MariaDB stack).
5. **Focused runtime comparison (Nuclio vs. OpenFaaS CE):** Because the lab's SmartComp 2026 paper already compared Nuclio with TinyFaaS (and Fermyon Spin cannot run native Python `onnxruntime` wheels), we compare **Nuclio (`--platform local`)** against **OpenFaaS CE on `Kind` with a local registry** (required because OpenFaaS CE enforces `imagePullPolicy: Always`). Both share the exact same model, preprocessing, dependencies, and CPU/RAM caps; we measure RAM footprint, deploy-to-ready time, cold start, and warm latency in our constrained offloading context.
6. **Model-based energy sensitivity (optional extension, post-minimum):** Once the exam minimum passes, we can add a sensitivity estimate of device Joules/request derived from local compute time and upload transfer time (`payload_bytes / configured_bandwidth`) using cited board and Wi-Fi power figures.