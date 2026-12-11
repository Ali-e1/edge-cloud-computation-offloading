# Implementation checkpoints

Resume the active part or start the first ready row below. Use the [group exam plan](GROUP_EXAM_PLAN.md) for scope and acceptance criteria. Reuse working code, run its check, record the result, evidence and next action here, then stop after one part. Mark a part verified only after its checks run.

## Checkpoint log

| Part | Owner | State | Verification | Evidence | Next action |
| --- | --- | --- | --- | --- | --- |
| 01 · Workload and pilot | Hira (workload), Ali (pilot) | Verified | `python -m pytest -q tests/test_workload.py`, [edge smoke check](README.md#run-the-local-edge-pilot) and [paired pilot](README.md#reproduce-the-paired-pilot) | [480 validated pairs](results/pilot.jsonl) · [reproduction notes](docs/feasibility-memo.md#3-paired-pilot-on-10-december-2026) | Revisit native Mac predictions and [course data suitability](data/README.md) before submission. |
| 02 · Three tiers | Ali | Verified | [Pinned tests](README.md#run-the-pinned-tests) and [three-tier check](README.md#check-all-three-tiers) from a clean clone | [Load check](results/tier-check.json) · [scripted faults](results/fault-controls.json) | Use the [frozen settings](config/topology.json) in Part 03. |
| 03 · Dispatcher | Hira | Ready | Planned check · `python -m pytest -q tests/test_dispatcher.py` with controlled clocks | Pending | Implement [placement, retry and recovery](GROUP_EXAM_PLAN.md#3-adaptive-dispatcher-safe-failover--offline-autonomy). |
| 04 · Experiments | Hira (runner/plots), Ali (faults) | Waiting for 03 | Planned check · run all four policies and scenarios, then `python -m experiments.summarize`. Check the accounting invariant. | [Scripted fault controls](README.md#reproduce-the-infrastructure-fault-checks) are ready. Dispatcher traces are pending. | Run the [experiment suite](GROUP_EXAM_PLAN.md#4-core-experiments) together. |
| 05 · Runtime comparison | Ali | Waiting for the course minimum | Check reference predictions on both runtimes and record the four metrics at equal resource caps. | Pending | Smoke-test one OpenFaaS CE invocation on Kind. |
| 06 · Architecture and optional extensions | Both | Waiting for 05 | Check documented commands against the repo. Test energy formulas and bounds if included. | Pending | Document request flow, faults and circuit-breaker states. |
| 07 · Release, paper and demo | Both | Waiting for release inputs | Regenerate identical summaries from shared traces and verify fresh live runs on both laptops. | Pending | Finish the [release checklist](GROUP_EXAM_PLAN.md#6-post-minimum-extensions-paper--exam-v1) and tag `exam-v1`. |
