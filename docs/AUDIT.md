# Refyn release audit

## Decision

Withhold release. The current runnable surface is a read-only project metadata API with operator authentication. A project row can be seeded by the test suite. An operator cannot submit a repository through an application endpoint. All seven release gates are open.

## Evidence by subsystem

| SRS sections | Evidence and gap | Release consequence |
|---|---|---|
| 1–3, scope, stack and architecture | FastAPI, SQLAlchemy and an ASGI authentication layer exist. Tests create a SQLite schema. No production migration or PostgreSQL driver is pinned. No UI, orchestrator, job worker, execution service or protected artifact store exists. | No deployable topology or end-to-end workflow. |
| 4, intake and analysis | URL, lexical path and digest helpers have unit coverage. No import route calls them. They cannot establish repo visibility, enforce checkout limits, inspect Git file modes, reject submodules or symlinks, persist a commit, or isolate snapshots. None of the three scanners is integrated. | Import and tool findings unavailable. |
| 5, migration and verification | No provider client, plans, patch applier, baseline, test freeze, target compilation, test execution or repair loop. | No revision can earn VERIFIED. |
| 6, review and operations | Current owner-scoped list/detail queries and API health probes work. Job polling, cancellation, deletion, retention, reviewer decisions, report and ZIP export are missing. | No evidence for either successful or denied state transitions. |
| 7–8, agents and persistence | No LangGraph nodes, checkpoints, leases, heartbeats or atomic claims. Only a partial projects table exists. Owner is a string with no users foreign key. No revision, test, finding, verification, approval or audit tables. | No recovery, concurrency or approval integrity guarantees. |
| 9, interfaces | Implemented GET routes cover project listing, details and both API health probes. File, symbol, dependency and job queries, project creation/deletion, run submission and all job actions are absent. Authenticated OpenAPI describes the current routes. | Route absence cannot count as proof of blocked export. |
| 10, security | Digest-based bearer auth and project ownership exercised over HTTP in process. HTTPS, proxy limits, secret rotation in deployment, quotas and runner isolation remain untested. No repository code execution or provider transmission path exists. | No basis for approving a deployment security boundary. |
| 11–12, NFRs and operations | No reference-host performance data, deadline enforcement, correlated job logs, backup, restore drill, rollback exercise or deployment stack. Backend CI configuration added, hosted execution pending. | Latency, durability, recovery and capacity targets unverified. |
| 13–14, evaluation and gates | Nine tests cover existing code. No curated migration fixtures, held-out benchmark, A/B/C comparison, runner integration, browser tests or end-to-end migration. | All release gates remain open. |
| 15–16, languages and refinements | No parser registry, source ranges, dependencies, language filters, syntax gates, complexity review or analysis-only state. | No supported language has demonstrated parsing or verified modernization. |

## Code findings

The production modules contain no TODO stubs, fabricated benchmark values or simulated verification outcomes found by inspection. The fixed liveness response reports only that the API handled a request. The earlier status matrix credited access checks on available routes but grouped seven independent release gates into one row. Readiness was absent, validation errors used a different envelope, and database errors lacked safe client diagnostics. The snapshot helper accepted path combinations that map to one Windows directory entry or treat a file as a directory. Regression tests now cover these cases.

## Verification limits

Local tests used Python 3.13, an in-process HTTP client and SQLite. pip check passed. The local Docker and PostgreSQL client executables were unavailable on PATH. PostgreSQL server connectivity, dependency vulnerability advisories, Linux deployment and hosted CI were not verified. Most release blockers are missing code and can be addressed independently of infrastructure.
