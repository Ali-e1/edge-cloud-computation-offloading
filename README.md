# Edge/cloud computation offloading

When should a constrained device run image recognition locally or send it to the edge or cloud? This single-laptop Distributed Systems project uses Docker, Nuclio and Toxiproxy. The current implementation measures device versus edge performance and checks three-tier prediction parity and load telemetry. Adaptive routing, failover and offline recovery are planned. The OpenFaaS comparison is deferred until the course minimum works.

| Document | Contents |
| --- | --- |
| [Feasibility memo](docs/feasibility-memo.md) | 2025–2026 ProSoDiAC/MDSLab repo audit, single-laptop emulation design, and Stack4Things scope boundary |
| [Group exam plan](GROUP_EXAM_PLAN.md) | Milestones, 3-tier emulation topology, 4 experiments, Nuclio vs. OpenFaaS CE benchmark, and submission deliverables |
| [Codex exam plan](CODEX_EXAM_PLAN.md) | 7 bounded build sessions with verification checks and checkpoint log |

## Run the local edge pilot

Start Docker with Linux containers and run these commands from the repository root. Compose builds a shared Python 3.11 + ONNX Runtime base image (`workload-base`), starts a constrained `device` container (`0.20 CPU` via `cpu_period=10000` / `cpu_quota=2000`, `512 MB RAM`, 1 ONNX thread), a two-CPU Nuclio `edge` worker (2 ONNX threads), Toxiproxy (`link`), and a one-shot `pilot-check`. [Nuclio portable execution](https://docs.nuclio.io/en/stable/reference/runtimes/python/python-reference.html#portable-execution)

```sh
docker compose up --build -d
docker compose logs -f pilot-check
```

A passing check prints a JSON record with `site_id=edge`, a verified 256-byte echo, 60 predictions checked against the frozen labels and confidences, and an `image-stats-v1` control. Missing or modified inputs fail the check. The checker exits with code 0 while `device`, `edge`, and `link` keep running.

The host endpoint is bound to `127.0.0.1:18080`. All requests below pass through Toxiproxy, calibrated to a realistic local Wi-Fi edge link (`5 ms` downstream delay, `5,120 KB/s` ≈ 40 Mbps upstream cap).

| Request | Response |
| --- | --- |
| `GET /health` | Worker readiness, `site_id`, `workload_version`, and ONNX thread count |
| `POST /echo` with raw bytes and `X-Request-ID` | `site_id`, `request_id`, payload size, and SHA-256 of the received bytes |
| `POST /classify` with JPEG/PNG bytes and `X-Request-ID` | `site_id`, `request_id`, `workload_version`, `label`, `confidence`, `latency_ms`, `payload_bytes` |
| `POST /stats` with the same input | Full-resolution RGB and grayscale statistics, dimensions, processing time and request metadata |

For example, these PowerShell commands verify both `/echo` and `/classify` from the host:

```powershell
curl.exe --fail-with-body -H "Content-Type: image/jpeg" -H "X-Request-ID: small-echo-1" --data-binary "@data/small/cat.jpg" http://127.0.0.1:18080/echo
Get-FileHash -Algorithm SHA256 data/small/cat.jpg
curl.exe --fail-with-body -H "Content-Type: image/jpeg" -H "X-Request-ID: small-cls-1" --data-binary "@data/small/cat.jpg" http://127.0.0.1:18080/classify
```

Run `docker compose run --rm pilot-check` to reapply the link toxics and repeat the check after a proxy restart. Run `docker compose down` to stop the pilot.

## Reproduce the paired pilot

Use Python 3.11+ on the host. Only its standard library and Docker Compose are needed. Start with the three-tier stack stopped. The first command builds the containers and replaces `results/pilot.jsonl` after both profiles pass. To preserve the checked-in run, add `--output results/my-pilot.jsonl`. The second command validates and summarizes the saved file without starting Docker.

```sh
python deploy/run_pilot.py
python deploy/run_pilot.py --summary-only
docker compose down
```

The pilot runs two warm trials per input in opposite site orders. See the [experiment notes](docs/feasibility-memo.md#3-paired-pilot-on-10-december-2026) for the two configurations, timing boundaries and observed results. To run the pinned workload, protocol and trace tests independently, use the test image.

```sh
docker build -f deploy/Dockerfile.base --target tests -t edge-offload-tests .
docker run --rm --network none edge-offload-tests
```

## Check all three tiers

Use Linux containers with cgroup v2. Stop the two-tier pilot first. The overlay adds a four-CPU cloud worker with two Nuclio workers, a separate proxy link and aggregate monitoring at both sites. Use the same Compose files for startup and shutdown.

```sh
docker compose -f docker-compose.yml -f deploy/tiers.yaml up --build -d --wait device edge cloud link
docker compose -f docker-compose.yml -f deploy/tiers.yaml build pilot-check
docker compose -f docker-compose.yml -f deploy/tiers.yaml run --rm -T pilot-check
docker compose -f docker-compose.yml -f deploy/tiers.yaml down
```

The check configures both links, validates all 60 encodings on each tier, then generates eight concurrent clients per remote site. It checks that load reaches capacity and returns to idle. See [the recorded check](results/tier-check.json). After the check and before shutdown, inspect `/health` through localhost ports 18080 (edge) and 18081 (cloud). The cloud's 45 ms downstream delay and 2,560 KB/s upload cap are emulation assumptions in [topology.json](config/topology.json).

In this mode, both requests and health checks traverse the same site proxy and gateway. `active_requests` counts work forwarded to Nuclio, including requests queued for a worker. It excludes the upload and downstream response delay. `capacity` counts Nuclio workers. `cpu_pct` samples the whole container every 250 ms relative to its CPU quota. The two-tier benchmark bypasses the monitoring gateway to preserve the original pilot path.

### Settings for the dispatcher

All four policies use the **1,000 ms** deadline in [config/topology.json](config/topology.json), measured with a monotonic clock from request issue. Before an adaptive remote attempt, reserve **40 ms** for local completion on a small image or **430 ms** on a large image. Start locally when the remaining budget is at or below the reserve. Otherwise cap the first remote attempt at the smaller of **600 ms** and the remaining time less that reserve. A remote is saturated when `active_requests / capacity >= 1.0` or `cpu_pct >= 90`. Missing or stale health also makes a remote ineligible for adaptive placement.

The reserves use the nearest-rank p95 of warm device classification in the calibrated [pilot](results/pilot.jsonl). The 57th of 60 sorted observations was 26.97 ms for small inputs and 341.78 ms for large ones. We added 25% and rounded **up** to the next 10 ms. Warm the device model before the warm routing trials and measure first-use latency separately in the cold-start experiment. The common deadline and first-attempt ceiling are experiment settings. Using the same deadline across policies lets us count on-time results consistently. The load threshold excludes a remote once all worker slots are occupied, with a second threshold for CPU pressure.

### Reproduce the infrastructure fault checks

Run this command from the repository root with Docker using Linux containers and Python 3.11+ on the host.

```sh
python experiments/faults.py --output results/my-fault-controls.json
```

The command creates a disposable Compose project with private ports, verifies predictions on all three tiers, and checks load at the edge and cloud. The Nuclio handler logs receipt of one designated request ID and holds that request. The host observes the matching log and kills that edge container. The scripted device client must observe the disconnect within its first-attempt budget and validate the same image locally under the same ID before the original deadline.

The command then restarts the edge, disables both Toxiproxy links, checks that both health probes fail, and runs three local predictions. After restoring both links it validates one remote prediction at each site and removes the test stack. The [saved report](results/fault-controls.json) records these fixed steps. Part 03 will exercise automatic placement and recovery through Hira’s dispatcher.

## Proposed Projects 2026

**UNIVERSITY OF MESSINA · DEPARTMENT OF ENGINEERING**

Guidelines and project descriptions

**Instructors:** Prof. Antonio Puliafito · Ilenia Ficili, Aamod Vyas  
**Issued:** November 2026

### 1 · General rules

**1.1 Group size.** Projects are carried out individually or in pairs. A group may not have more than two students.

**1.2 Choice of project.** Each group chooses one project from the list in Section 3, writes its members’ names against that project in the assignment list in Section 6, and communicates its choice to the course instructors, who confirm the assignment.

**1.3 Scope.** Each project states a minimum result, which is required, and extensions, which are optional and may be attempted once the minimum result has been achieved.

**1.4 Evidence.** Every claim in the report must be supported by the group’s own experiments or by a cited source. Results that did not meet expectations must also be reported, together with an explanation.

**1.5 Original work.** Any external code, text or data used in the project must be acknowledged, and its licence must be respected. The use of AI assistants must be declared in the report, stating what they were used for.

**1.6 Data.** Real personal data must not be collected or processed. Where real devices are not available, simulated, recorded or publicly available data may be used.

### 2 · Deliverables

Each group submits the following. Submission dates will be announced by the course instructors.

**2.1 Source code repository,** with a README file describing how to install and run the system and how to reproduce the reported results.

**2.2 Written report** of four to six pages, structured as a research paper: abstract, introduction, related work, method, experiments and results, limitations and ethical considerations, references.

**2.3 Oral presentation,** consisting of a ten-minute demonstration of the system, followed by questions.

### Assigned project

| Student | Student ID |
| --- | --- |
| Ali Esmaeili | 588959 |
| XXX Hira | 586879 |

**Level:** Intermediate  
**Suggested tools:** Serverless-style functions at the edge and in the cloud; Stack4Things (extension)

A device with little power (a board, a phone, a UGV) must run a heavy task such as image recognition. It can run it locally, send it to an edge node or to the cloud: each choice has a different latency, energy cost, and dependence on the network. The group builds a system that decides where to run each task, using the functions as small services deployed at the edge and in the cloud (serverless style), and falls back to another location when one fails or is overloaded.

- **Minimum result:** The same task deployed on device, edge and cloud; a decision policy based on measured latency and load; failover when the edge node stops.
- **Extensions:** The task deployed on boards as a Stack4Things plugin; a learned policy; energy estimated on the device.

---

**AI assistance note:** Codex and Antigravity (AGY) were used for planning, architecture review, and development assistance.
