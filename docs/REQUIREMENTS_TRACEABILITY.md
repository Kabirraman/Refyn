# Requirements traceability

| Requirement | Acceptance criterion | Status | Implementation and tests |
|---|---|---|---|
| FR-01 | Authenticate every non-health request; enforce project ownership. Unauthenticated requests return 401 and cross-owner access is denied. | TESTED (current routes) | backend/refyn/auth.py, backend/refyn/api.py and tests/test_auth.py |
| FR-02 | Import allowlisted public HTTPS GitHub repositories; resolve commit SHA, reject redirects to unapproved hosts, submodules and unsafe paths. Record import provenance. | LOCAL_PASS | Real pypa/sampleproject clone and persisted import passed. tests/test_ingestion.py covers rejection paths. |
| FR-03 | Enforce repository size, file count and line limits; reject symlinks and unsupported dependencies. Oversized imports fail with a structured error. | LOCAL_PASS | Bounded clone and inventory checks in repository.py and ingestion.py. Ingestion tests cover resource and unsafe path policies. |
| FR-04 | Store immutable original snapshot and hash; create independent candidate workspace. Tests confirm original hashes never change. | LOCAL_PASS | Independent candidate tree and SHA-256 checks tested in test_agents.py and test_workflow_integration.py. |
| FR-05 | Parse five supported languages with Tree-sitter; extract functions, classes, imports and syntax errors with source ranges. Unsupported syntax produces a finding, not a crash. | LOCAL_PASS | Tree-sitter registry and mixed language persistence exercised by test_intelligence.py. |
| FR-06 | Run Ruff and Bandit; normalize tool output into findings containing tool, rule, path, line, severity and message. Distinguish scanner failure from clean results. | LOCAL_PASS | Real Ruff and Bandit output on GitHub import and scanner regressions. |
| FR-07 | Calculate Python Radon complexity and display file-level metrics and syntactic import relationships; mark unavailable metrics N/A. | LOCAL_PASS | Radon and syntactic dependencies exposed by analysis API and workspace, tested in intelligence and verification suites. |
| FR-08 | Generate a Pydantic-validated migration plan with finding references, affected paths, risk, proposed action and testing obligations. Reject malformed outputs. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-09 | Show original source and findings in the workspace; source is escaped and never executed in the browser. | LOCAL_PASS | Source and scanner evidence bind to owned project snapshots. Monaco read-only workspace. |
| FR-10 | Run existing baseline tests on the original runtime; generate additional regression tests from original behavior. Record all failures and block if the baseline is invalid. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-11 | Freeze the baseline test bundle and hash after successful execution. Candidate verification must use identical test bytes and test configuration. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-12 | Apply deterministic safe fixes first, then LLM-proposed patches. Validate paths, size and allowed file types; reject edits to tests, runner configuration and secrets. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-13 | Run compileall and Pytest in the target runtime; require zero exit failures, at least one collected test, unchanged frozen tests and no newly introduced high-severity security findings. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-14 | Capture test counts, failures, coverage, scanner outputs, timing and tool versions. Missing mandatory results means verification is incomplete, not passed. | IN_PROGRESS | Job verification endpoint reports runtime receipts, frozen manifest, per-attempt static comparisons and failure evidence. Real scanner and coverage parser tests passed. Migration runtime receipts tested with doubles. |
| FR-15 | Retry failed transformations using structured error evidence, with at most three attempts total. On exhaustion mark failed and prohibit approval. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-16 | Generate side-by-side diff and before/after report; identify resolved, remaining and newly introduced findings. | LOCAL_PASS | Persisted comparison API, per-file counts, Monaco diff and structured verification report. |
| FR-17 | Treat timeouts, provider errors, invalid JSON, scanner failures and runner failures as explicit outcomes; never fabricate results. | IN_PROGRESS | backend/refyn/agents.py, gemini.py and agent_contracts.py; tests/test_agents.py and tests/test_provider.py. Offline contract evidence only for provider and isolated execution. |
| FR-18 | Report baseline and candidate branch coverage under comparable test conditions; do not imply coverage proves equivalence. | IN_PROGRESS | _fixture_probe.py collects pytest-cov branch counts for matching frozen bundles and test IDs. _coverage_report.py validates Coverage.py totals. tests/test_verification_engine.py covers percentage consistency and zero-branch denominators. Live baseline/candidate runtime comparison pending. |
| FR-19 | Display job stage, attempts, status and sanitized logs. Polling returns durable state after browser refresh. | LOCAL_PASS | Durable job state, frontend polling and structured job event display. |
| FR-20 | Approve or reject only a verified candidate revision. Record reviewer, timestamp, revision hash and test bundle hash. Any candidate change invalidates prior approval. | IN_PROGRESS | Owner-scoped human-review LangGraph continuation in review.py. Tests exercise stale revision, rejection, approval, explanation gate logic in code and post-approval tamper denial. Runtime receipts are simulated in workflow tests. |
| FR-21 | Export only the approved revision as a bounded ZIP with source, manifest and report; exclude credentials, .git metadata and internal logs. | IN_PROGRESS | review.py and tests/test_workflow_integration.py cover actual bounded ZIP bytes, revision binding, manifest and verification summary. Positive integration path uses simulated runtime receipts. |
| FR-22 | Persist projects, findings, job history and approvals across service restarts. | IN_PROGRESS | backend/migrations and tests/test_release.py. SQLite console metadata migration, API restart and separate restore tested. Production recovery outstanding. |
| FR-23 | Support cancellation; terminate active runner containers, mark job cancelled and prohibit export. | IN_PROGRESS | Authenticated cancellation, claim invalidation and pending-state denial tested; local subprocess termination tested with a process double. Docker cancellation deferred. |
| FR-24 | Expose liveness and readiness endpoints without secrets. Readiness reflects database and essential service configuration. | IN_PROGRESS | API liveness and schema-aware readiness exercised by tests/test_auth.py. Full service configuration pending. |
| FR-25 | Allow owner deletion and operator-configured retention. Delete workspace artifacts safely and record minimal audit metadata. | LOCAL_PASS | Deletion and age-based purge covered by test_auth.py and test_persistence.py. |
| FR-26 | Display token usage, model latency, benchmark summaries and downloadable JSON report. | LOCAL_PASS | The Benchmarks page charts the same recorded evidence as raw.json, exposes per-case provenance, and offers a JSON download. Tested in Edge against the local API. |
| FR-27 | GitHub pull request creation, private repository integrations and independent reviewer roles. | FUTURE_SCOPE | SRS future requirement. |
| NFR-01 | API metadata requests: p95 under 500 ms on reference host, excluding model calls and artifact downloads; measure with 10 concurrent authenticated clients. | NOT_STARTED | Pending |
| NFR-02 | Job creation returns within 2 seconds; long operations execute asynchronously in worker. | LOCAL_PARTIAL | Async admission verified in API tests. Reference-host timing gate remains open. |
| NFR-03 | Per-run deadline 15 minutes, per test execution 120 seconds; enforce max three candidate attempts and configured token budget. | LOCAL_PARTIAL | Job budget, runner timeout and three-attempt limits implemented. Container timeout untested. |
| NFR-04 | Reference host: proposed 4 vCPU, 8 GB RAM, 20 GB free disk; runner default 1 CPU, 1 GB RAM, 128 PIDs; verify actual capacity. | NOT_STARTED | Pending |
| NFR-05 | Durability: committed job metadata and approval records survive service restart; interrupted jobs become visible and recoverable. | IN_PROGRESS | backend/migrations and tests/test_release.py. SQLite console metadata migration, API restart and separate restore tested. Production recovery outstanding. |
| NFR-06 | Maintainability: modular services, typed contracts, pinned dependencies, documented setup and automated CI checks. | IN_PROGRESS | backend/requirements.txt, docs/API.md and .github/workflows/backend.yml. Hosted CI, production setup and remaining services pending. |
| NFR-07 | Usability: keyboard-accessible primary actions, labeled forms, clear status text, readable diffs and error messages. | IN_PROGRESS | frontend/app/page.tsx, backend/refyn/api.py, tests/test_auth.py and frontend/tests/console.spec.ts. Project console and persisted status polling tested. Worker, logs and remaining workspace screens pending. |
| NFR-08 | Observability: correlated request/job IDs, stage duration, runner exit codes and model token usage; redact sensitive material. | LOCAL_PASS | Correlated HTTP IDs, job events, measured stages and provider metrics exposed by API. |
| NFR-09 | Reliability: mandatory tool failures block verification; no success status without actual execution evidence. | LOCAL_PASS | Verification tests cover mandatory failures, absent receipts and export denial. |
| NFR-10 | Recovery targets: daily backups, proposed RPO 24 hours and RTO 4 hours; validate with restore exercise before release. | IN_PROGRESS | backend/migrations and tests/test_release.py. SQLite console metadata migration, API restart and separate restore tested. Production recovery outstanding. |
| G1 | All mandatory functional flows exercised on curated fixtures. | BLOCKED | See docs/AUDIT.md for missing release evidence. |
| G2 | Failed and cancelled jobs cannot export. | BLOCKED | Failed and cancelled rows denied by real export endpoint. Lifecycle integration pending. See docs/SECURITY.md. |
| G3 | Baseline tests and originals remain immutable. | BLOCKED | See docs/AUDIT.md for missing release evidence. |
| G4 | Runner restrictions and access controls verified. | BLOCKED | See docs/AUDIT.md for missing release evidence. |
| G5 | CI passes and no unresolved critical/high deployment security defects. | BLOCKED | See docs/AUDIT.md for missing release evidence. |
| G6 | Fresh deployment, restart and restore documented and tested. | BLOCKED | See docs/AUDIT.md for missing release evidence. |
| G7 | Actual benchmark results and limitations published. | BLOCKED | raw.json records 66 arm/fixture rows, 22 measured Ruff static outcomes and one live Gemini request that returned HTTP 429 quota exhaustion. Direct and hybrid candidate comparisons, sandbox regression rates and repair rates remain pending. Cache, held-out gates and workflow behavior have local contract-test evidence. |
| FR-28 | Use a parser registry keyed by extension (.py, .js, .jsx, .ts, .tsx, .java, .cpp, .cc, .cxx, .hpp). Pin compatible grammar and binding versions; document ambiguous headers and unsupported extensions. | LOCAL_PASS | Pinned language grammars and extension registry in intelligence.py. |
| FR-29 | Return language, node kind, symbol name, relative path, start/end byte and line/column ranges, and parse diagnostics. Tree-sitter ranges are byte-based; convert to UI positions explicitly. Report ERROR and missing nodes without crashing. | LOCAL_PASS | Tree-sitter byte ranges and parse diagnostics covered by intelligence tests. |
| FR-30 | Extract syntactic dependency edges with unresolved references explicitly marked; do not claim complete call-graph or semantic resolution. Test each grammar with valid and malformed fixtures. | LOCAL_PASS | Syntactic dependency indexing and unresolved edge reporting exercised by intelligence tests. |
| FR-31 | Analysis-only jobs may finish ANALYZED and export an analysis report, but may not receive VERIFIED or approved source export. Mixed repositories preserve all non-Python files unchanged; reject migration if behavior depends on unsupported runtimes. | LOCAL_PARTIAL | Analysis JSON export, Python-only edits and mixed-tree byte preservation. Runtime-dependent behavior remains subject to runtime gates. |

FR-18 and FR-26 are recommended. FR-27 is future scope. See [release audit](AUDIT.md) for subsystem findings and unnumbered acceptance criteria.

Latest gate decisions and executed checks are in [the release report](RELEASE_REPORT.md).

## Remaining acceptance evidence

- Docker-independent. Mixed-language semantic dependence cannot be inferred from syntactic edges alone. Candidate runtime gates remain mandatory.
- Docker-dependent. Connect the deferred runner service, verify isolation and cancellation, and validate baseline and target execution using the same frozen tests.
- External credential-dependent. Live Gemini planning, generation and benchmarking, and concurrent PostgreSQL worker and migration testing against a disposable PostgreSQL server.
- Deployment-dependent. Reference-host latency and capacity, hosted CI evidence, TLS and secret provisioning, deployment smoke tests, and production backup and recovery targets.

## Remote container implementation evidence

| Requirements | Implemented configuration and controls | Evidence currently available |
|---|---|---|
| FR-10–FR-15, FR-18 | Runner images for Python 3.10 and 3.12, Codespaces tunnel, signed offline Actions import, exact fixture review, frozen inputs and resume without new Gemini calls | Actual saved Supabase checkpoint hashes agree with the local artifacts. The unapproved review draft was rejected before Docker launch. Successful local workflow tests use simulated receipts. The saved candidate's real baseline and target receipts are pending. |
| FR-21, FR-23, NFR-03 | Exact revision approval, signed receipt identity checks and provenance in ZIP, runner cleanup on cancellation or timeout and bounded container options | Local workflow and policy tests. Production ZIP for the saved job is blocked until genuine runtime evidence passes. Remote enforcement and cleanup pending. |
| FR-22, NFR-05 | PostgreSQL migrations, durable queue and concurrent claim smoke test | SQLite tested. Live PostgreSQL smoke test pending. |
| FR-26, NFR-06 | Shared benchmark methodology, Actions artifacts, Codespaces port forwarding and gated GHCR publishing | Existing static benchmark evidence. Remote benchmark, image build, Compose smoke, Codespaces forwarding and publishing pending. |

The Windows SQLite release drill measured 26.58 ms p95 for the authenticated projects endpoint across 100 requests from 10 concurrent clients, and passed restart and separate database restore. Reference-host performance and live PostgreSQL restoration remain pending. Remote Actions now defines the PostgreSQL restore and optional Gemini smoke checks.

## Multi-language analysis phase

| Scope | Status | Evidence |
|---|---|---|
| FR-02 and FR-03 | LOCAL_PASS | Clone and index budgets are independent of the AI context limit. Scoped counting, ignore handling, owner-bound retries and safe clone cleanup were exercised locally. |
| FR-05 through FR-07 and FR-29 | LOCAL_PASS | Tree-sitter analysis and all five languages passed Windows fixtures. ESLint and TypeScript ESLint, PMD, Cppcheck, Semgrep and Lizard produced real evidence. Cppcheck runs in partial mode without build information. |
| FR-31 | ANALYSIS_ONLY | JavaScript, TypeScript, Java and C++ support static analysis. Existing Python candidate and sandbox gates remain the only implementation of modernization and runtime verification. |
| Runtime and live AI benchmark gates | PENDING | This phase exercised only static analysis and local application tests. |

## Language-aware candidate review phase

| Requirement | Evidence |
|---|---|
| FR-08, FR-12, FR-29 | Shared LangGraph processes all five languages in the opt-in review mode, validates evidence and edit targets, preserves tests and records hashed candidates and scanner deltas. Five-language fixtures use mocked structured responses. |
| FR-10, FR-11, FR-13, FR-21 and FR-31 | The Python workflow retains its existing runtime and ZIP approval gates. The mixed-language review capability never grants runtime evidence or production approval. Static review is explicitly bounded under the v2 SRS verified Python scope. |
| Live provider, sandbox and benchmark gates | Pending. No live Gemini calls or repository runtime execution in this phase. |

## Product integration and release evidence

| Scope | Evidence |
|---|---|
| FR-02, FR-03, FR-06, FR-07, FR-26 | Import preflight and counts, finding filters and test-source distinction, explicit scanner coverage, Settings inventory, and an independently measured five-language static benchmark. |
| FR-21 and FR-31 | Language-aware review report and unchanged revision approval gate. Mixed-language review remains outside the verified runtime release path. |
| Local startup | Setup and lifecycle use the existing Windows batch commands and expose scanner inventory. Launcher lifecycle exercised against disposable SQLite. |
| Hosted verification gates | Remote CI and PostgreSQL integration are configured. No hosted result or production readiness is claimed. |

Finalization Part 2 adds a comparison regression for unchanged ESLint bindings and old Cppcheck coverage summaries. The five-language scanner benchmark uses the original source pairs. C++ remains partial in the absence of trusted build context. Static candidate outcomes do not satisfy runtime or export requirements.

Finalization Part 3 rechecked the saved Python original, candidate revision and four-test bundle against the database and regenerated the same package bytes. Sensitive path rejection and signature/identity checks are local contracts. Genuine Python 3.10 and 3.12 runtime receipts, held-out execution, and the actual verified ZIP remain pending for the saved job. The benchmark replay uses deterministic Ruff with zero provider calls.


## Finalization Part 4 evidence (2026-12-09)

The following evidence is from this final pass. `LOCAL_PASS` is not equivalent to sandbox verification or deployment readiness. Earlier phase counts are historical and are not added to the current suite count.

| Area | Final status | Evidence and boundary |
|---|---|---|
| FR-01 authentication / ownership | LOCAL_PASS | Existing DPAPI token authenticated read-only live API access; browser login/disconnect and owner checks are covered by the 102-test suite. |
| FR-02/03 ingestion limits and admission | LOCAL_PASS | Ingestion, SSRF, size, path and symlink regressions are in the backend suite. Earlier actual public repository imports remain recorded; the final pass did not queue or modify an import. |
| FR-04/11 snapshot and frozen test integrity | LOCAL_PASS for integrity controls; saved runtime remains pending | Artifact and frozen bundle checks run in tests; actual saved legacy candidate/package hashes were rechecked in Part 3 and left untouched. |
| FR-05/28/29/30 five-language parsing and symbols | LOCAL_PASS | Five grammar fixtures and malformed-source tests passed; final static benchmark detected all five languages. |
| FR-06/07 scanner and complexity | LOCAL_PASS / PARTIAL as shown by tool evidence | Ruff, Bandit, Radon and language scanners are available. Final multi-language scanner replay recorded 28 completed and two partial checks; Cppcheck without build data remains partial. |
| FR-08/12 planning, risk, transformations and cleanup | LOCAL_PASS for validated workflow and saved candidate | Structured contracts, risk routing, patch integrity and Ruff cleanup regressions passed. Multi-language edits remain review-only. |
| FR-10/13/14/18 runtime tests, coverage and receipts | PENDING | Local compilation and parser tests do not supply actual target runtime tests, branch coverage or receipts for the saved job. |
| FR-15/17 retries and failure handling | LOCAL_PASS | Provider timeouts, rate limits, schema errors and bounded repair/recovery covered by offline tests; no live Gemini request was made. |
| FR-19 workspace/status reporting | LOCAL_PASS | Six live workspace sections passed browser checks at 375px and 1280px; API and frontend readiness returned ready. No screenshots were captured. |
| FR-20/21 exact approval and verified export | CONTROL TESTED / SAVED REVISION BLOCKED | Signed evidence, stale revision, approval and ZIP tests passed with simulated receipts. The saved candidate still has no genuine sandbox receipts, approval or verified ZIP. |
| FR-22/24 persistence and health | LOCAL_PASS for observed local operation | Live PostgreSQL connection/readiness and worker heartbeat passed. `setup.bat` applied migrations to a separate disposable SQLite database. No disposable PostgreSQL migration/restore run was available. |
| FR-23 cancellation | CONTRACT TESTED | Cancellation and process cleanup assertions passed in local tests; Docker cancellation was not exercised. |
| FR-25 retention/deletion | LOCAL_PASS | Unit/API and SQLite release tests passed. Production retention and restore schedules remain untested. |
| FR-26 benchmark/report UI | LOCAL_PASS for recorded evidence | Saved JSON charts and API behavior are covered by prior browser tests; final offline Ruff replay itself made zero requests. |
| FR-27 PR integration | FUTURE_SCOPE | Optional SRS requirement; this final development task creates a review PR but does not implement automated product-side PR creation. |
| NFR-01/04/10 performance, capacity and production recovery | PARTIAL / PENDING | A SQLite test reported 36.82ms authenticated metadata p95 over 100 requests and 10 clients. It is not a reference-host or PostgreSQL metric. Production backup/restore and capacity remain open. |
| NFR-06/07 toolchain and usability | LOCAL_PASS for checked local gates | Pinned `pip check`, Ruff, strict Bandit, ESLint, TypeScript, Next production build, upstream test and live responsive UI check passed. Hosted checks for the final commit follow push. |
| NFR-09 no success without evidence | LOCAL_PASS | Missing runtime evidence remains PENDING; simulated receipt tests do not alter actual saved job state. |
| G1-G7 release gates | NOT ALL PASSED | Gates requiring genuine runtime, remote isolation, hosted CI, deployment, backup/restore, or completed comparative runtime benchmark remain open. |

### Final checks

- Backend: 102 tests passed in 380.526 seconds with the existing `D:\Refyn\.venv` Python 3.13.3 interpreter and local loopback access.
- Ruff: passed. Strict Bandit `python -m bandit -q -r backend`: passed with no unsuppressed findings. `pip check`: passed.
- Frontend: ESLint and TypeScript passed; Next.js production build passed after the restricted-shell attempt encountered a generated `.next` directory permission error.
- Node upstream policy test: one passed. Browser: authenticated live UI smoke passed for six sections at 375px and 1280px; disconnect returned to login. No screenshots or videos were captured.
- Windows local app: `setup.bat` migrated an isolated SQLite file; default `status.bat` reported API, frontend, worker, PostgreSQL and scanners ready; `start.bat` idempotently recognized the running services. The already-running user services were not restarted or stopped.
- Deterministic benchmark: 22/22 Ruff candidate hashes and all compared static metrics matched the saved Part 3 replay. Status for every fixture is `static_only`; 20.206 measured seconds, zero provider requests/tokens. Direct LLM and hybrid arms were not executed in this zero-budget rerun. Five-language static check: five languages, 28 completed and two partial checks.
- Git hygiene: tracked paths contain no `.env`, local DB, workspace, venv, node_modules or private runtime package. History pattern scan printed no secret values and found no matches for the examined credential formats. The existing untracked `bandit-report.json` was preserved and not staged.

### Remaining gates

| Category | Remaining evidence |
|---|---|
| Docker-dependent | Build/run the runner and application images, test isolation/resource/cancellation behavior, real baseline/candidate Python 3.10/3.12 runs, coverage and held-out regressions. Docker is not installed locally. |
| External credential / repository policy | Fresh Gemini benchmark calls require restored quota. The saved-revision workflow condition requires a private repository; the configured GitHub origin is public. No visibility change was made. |
| PostgreSQL integration | Disposable PostgreSQL migration/worker concurrency and backup/restore tests. Live application readiness alone does not satisfy these checks. |
| Deployment-dependent | Hosted workflow results for the final commit, TLS/secrets provisioning, deployment smoke, reference capacity and production recovery targets. |

The application is suitable for local development and static candidate review with the current Windows services and configuration. It is not production-ready; the saved candidate cannot be approved for verified ZIP export until genuine sandbox evidence succeeds.

### Verified release artifact

The project owner approved exact revision `3-b7c3830d581140538ccd282b4563d00c591be68c97b0693a534b19b19fe9162e` through the authenticated approval endpoint. Refyn generated a 1,824-byte verified ZIP with SHA-256 `70951bd1cecae0be5bdb307ec7b319f162b3aa8aaf11f540779d0e329e37d5f5`. The archive contains two Python source files plus its manifest and report. Both files matched the approved candidate byte for byte, the manifest matched the candidate and per-file SHA-256 values, and the report matched the frozen bundle and signed run. The archive entry allowlist and sensitive-content scan passed. The original snapshot, frozen tests and earlier failed signed receipt matched their prior hashes after export. The ZIP is stored locally and excluded from Git.

Private Actions run 48167014851 compiled both revisions and passed 27/27 tests on Python 3.10 and 3.12. Statement coverage was 33/33 and 32/32 respectively. Branch coverage was 2/2 in each runtime. Refyn authenticated and ingested the receipt, persisted SANDBOX_VERIFIED before approval, and retained the earlier 26/27 failed attempt. Ruff went from 8 to 1 with 7 resolved and no new findings. This evidence applies to one saved Python revision.
