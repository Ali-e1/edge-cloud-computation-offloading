# Edge/cloud computation offloading

When is sending an image to the edge or cloud faster than running MobileNetV2 on the device? We emulate all three sites on one laptop with Docker, Nuclio and Toxiproxy. A script handles local fallback in the current fault tests. [Adaptive routing](GROUP_EXAM_PLAN.md#3-adaptive-dispatcher-safe-failover--offline-autonomy) is the next step.

[Team scope and ownership](GROUP_EXAM_PLAN.md) · [Current checkpoint](CODEX_EXAM_PLAN.md) · [Measurements and interpretation](docs/feasibility-memo.md)

## Check all three tiers

Run from the repository root with Docker Compose and Linux containers using cgroup v2. If the two-tier pilot is running, stop it with `docker compose down` first.

```sh
docker compose -f docker-compose.yml -f deploy/tiers.yaml up --build -d --wait device edge cloud link
docker compose -f docker-compose.yml -f deploy/tiers.yaml build pilot-check
docker compose -f docker-compose.yml -f deploy/tiers.yaml run --rm -T pilot-check
```

The check compares 60 predictions per site with the reference outputs. It then uses eight concurrent clients to verify that each remote reaches capacity and returns to idle. Inspect `/health` on localhost ports 18080 (edge) and 18081 (cloud) before shutting down.

```sh
docker compose -f docker-compose.yml -f deploy/tiers.yaml down
```

## Reproduce the infrastructure fault checks

With Python 3.11+ on the host, run the scripted demo in its own disposable Compose project.

```sh
python experiments/faults.py --output results/my-fault-controls.json
```

Once the edge logs the request ID, the host kills the edge container. The device must validate the same request locally before the original deadline. The script then restarts the edge, cuts both links, checks three local predictions and verifies both remotes after reconnecting. [Recorded run](results/fault-controls.json)

[Routing settings](config/topology.json) · [How we chose the fallback reserves](docs/feasibility-memo.md#warm-local-fallback-reserves)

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

The pilot checks a 256-byte echo, 60 predictions and image statistics. After a proxy restart, use `docker compose run --rm pilot-check` to restore the link settings. To check one image from PowerShell, compare the echo hash with the local hash and inspect the prediction.

```powershell
curl.exe --fail-with-body -H "Content-Type: image/jpeg" -H "X-Request-ID: small-echo-1" --data-binary "@data/small/cat.jpg" http://127.0.0.1:18080/echo
Get-FileHash -Algorithm SHA256 data/small/cat.jpg
curl.exe --fail-with-body -H "Content-Type: image/jpeg" -H "X-Request-ID: small-cls-1" --data-binary "@data/small/cat.jpg" http://127.0.0.1:18080/classify
```

All POST requests need an `X-Request-ID`. Use `/echo` for raw bytes, `/classify` for inference and `/stats` for full-resolution image statistics. Stop the pilot with `docker compose down`.

### Reproduce the paired pilot

The first command checks and summarizes the saved trace with Python 3.11+ alone. Stop the three-tier stack before running the second command, which benchmarks both profiles. **A fresh run without `--output` replaces the committed trace.** [Method and timings](docs/feasibility-memo.md#3-paired-pilot-on-10-december-2026)

```sh
python deploy/run_pilot.py --summary-only
python deploy/run_pilot.py --output results/my-pilot.jsonl
docker compose down
```

## Assigned project

University of Messina · Distributed Systems, 2026

| Student | Student ID |
| --- | --- |
| Ali Esmaeili | 588959 |
| XXX Hira | 586879 |

A device with little power (a board, a phone, a UGV) must run a heavy task such as image recognition. It can run it locally, send it to an edge node or to the cloud: each choice has a different latency, energy cost, and dependence on the network. The group builds a system that decides where to run each task, using the functions as small services deployed at the edge and in the cloud (serverless style), and falls back to another location when one fails or is overloaded.

- **Minimum result:** The same task deployed on device, edge and cloud; a decision policy based on measured latency and load; failover when the edge node stops.
- **Extensions:** The task deployed on boards as a Stack4Things plugin; a learned policy; energy estimated on the device.

---

**AI use** · Codex and Antigravity helped with planning, design review, coding and documentation.
