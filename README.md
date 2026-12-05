# Edge/cloud computation offloading

Can a constrained device offload compute-heavy ML inference to edge or cloud when it pays off, recover within deadline when the edge fails, and keep operating locally when connectivity is completely severed? For the Distributed Systems exam, Ali and Hira build a **single-laptop reproducible** 3-tier serverless offloading system (`Docker + Nuclio + Toxiproxy`), evaluate latency/load-aware routing, failover, and offline autonomy, and compare Nuclio against OpenFaaS CE (`exam-v1`).

| Document | Contents |
| --- | --- |
| [Feasibility memo](docs/feasibility-memo.md) | 2025–2026 ProSoDiAC/MDSLab repo audit, single-laptop emulation design, and Stack4Things scope boundary |
| [Group exam plan](GROUP_EXAM_PLAN.md) | Milestones, 3-tier emulation topology, 4 experiments, Nuclio vs. OpenFaaS CE benchmark, and submission deliverables |
| [Codex exam plan](CODEX_EXAM_PLAN.md) | 7 bounded build sessions with verification checks and checkpoint log |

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
| Hira (surname TBD) | 586879 |

**Level:** Intermediate  
**Suggested tools:** Serverless-style functions at the edge and in the cloud; Stack4Things (extension)

A device with little power (a board, a phone, a UGV) must run a heavy task such as image recognition. It can run it locally, send it to an edge node or to the cloud: each choice has a different latency, energy cost, and dependence on the network. The group builds a system that decides where to run each task, using the functions as small services deployed at the edge and in the cloud (serverless style), and falls back to another location when one fails or is overloaded.

- **Minimum result:** The same task deployed on device, edge and cloud; a decision policy based on measured latency and load; failover when the edge node stops.
- **Extensions:** The task deployed on boards as a Stack4Things plugin; a learned policy; energy estimated on the device.

---

**AI assistance note:** Codex and Antigravity (AGY) were used for planning, architecture review, and development assistance.
