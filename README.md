# Edge/cloud computation offloading

This Distributed Systems project measures when a constrained device should run image recognition locally or send it to an edge or cloud worker. Docker, Nuclio and Toxiproxy emulate the three sites on one laptop.

[Team scope and ownership](GROUP_EXAM_PLAN.md) · [Current checkpoint](CODEX_EXAM_PLAN.md) · [Measurements and interpretation](docs/feasibility-memo.md)

## Check all three tiers

Run from the repository root with Docker Compose and Linux containers using cgroup v2. If the two-tier pilot is running, stop it with `docker compose down` first.

```sh
docker compose -f docker-compose.yml -f deploy/tiers.yaml up --build -d --wait device edge cloud link
docker compose -f docker-compose.yml -f deploy/tiers.yaml build pilot-check
docker compose -f docker-compose.yml -f deploy/tiers.yaml run --rm -T pilot-check
```

A passing check validates the frozen predictions for all 60 encodings on each tier. It sends eight concurrent clients to each remote and verifies that outstanding requests reach worker capacity and return to idle. Both inference and health checks traverse the same site link. Inspect `/health` on localhost ports 18080 (edge) and 18081 (cloud), then stop the stack with the same Compose files.

```sh
docker compose -f docker-compose.yml -f deploy/tiers.yaml down
```

## Reproduce the infrastructure fault checks

With Python 3.11+ on the host, run the scripted demo in its own disposable Compose project.

```sh
python experiments/faults.py --output results/my-fault-controls.json
```

The host kills the edge after its worker logs receipt of the target request. The device must validate that same request ID locally before its original deadline. The demo then restarts the edge, cuts both remote links, checks that their health probes fail, completes three local predictions, and validates both remotes after reconnect. It removes its test stack on exit. [Recorded run](results/fault-controls.json)

### Settings for the dispatcher

The frozen deadline, fallback reserves and load thresholds live in [topology.json](config/topology.json). See the [placement and retry rules](GROUP_EXAM_PLAN.md#3-adaptive-dispatcher-safe-failover--offline-autonomy) and [how the reserves were chosen](docs/feasibility-memo.md#warm-local-fallback-reserves).

## Run the pinned tests

```sh
docker build -f deploy/Dockerfile.base --target tests -t edge-offload-tests .
docker run --rm --network none edge-offload-tests
```

## Reproduce the earlier two-tier pilot

### Run the local edge pilot

Stop the three-tier stack first. The base Compose file runs the constrained device and a single edge worker with a direct Toxiproxy-to-Nuclio link. [Nuclio portable execution](https://docs.nuclio.io/en/stable/reference/runtimes/python/python-reference.html#portable-execution)

```sh
docker compose up --build -d
docker compose logs -f pilot-check
```

The one-shot check exits with code 0 after validating a 256-byte echo, 60 predictions and the image-statistics control. After a proxy restart, run `docker compose run --rm pilot-check` to reapply the link settings and repeat the check. The host can also verify the echo hash and inspect a single prediction through the proxy.

```powershell
curl.exe --fail-with-body -H "Content-Type: image/jpeg" -H "X-Request-ID: small-echo-1" --data-binary "@data/small/cat.jpg" http://127.0.0.1:18080/echo
Get-FileHash -Algorithm SHA256 data/small/cat.jpg
curl.exe --fail-with-body -H "Content-Type: image/jpeg" -H "X-Request-ID: small-cls-1" --data-binary "@data/small/cat.jpg" http://127.0.0.1:18080/classify
```

`GET /health` reports site, readiness, workload version and thread count. Each POST takes encoded bytes and an `X-Request-ID`, and returns the site and request IDs. Use `/echo` for a byte count and hash, `/classify` for label, confidence, version, latency and payload size, or `/stats` for full-resolution image statistics. Stop the pilot with `docker compose down`.

### Reproduce the paired pilot

Use Python 3.11+ and start with the three-tier stack stopped. The first command checks and summarizes the committed trace without Docker. The second runs both CPU/link profiles and saves fresh measurements to a separate file. Running `python deploy/run_pilot.py` without `--output` replaces the committed trace after both profiles pass. [Method and timings](docs/feasibility-memo.md#3-paired-pilot-on-10-december-2026)

```sh
python deploy/run_pilot.py --summary-only
python deploy/run_pilot.py --output results/my-pilot.jsonl
docker compose down
```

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
