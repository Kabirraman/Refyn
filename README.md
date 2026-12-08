# Refyn

Refyn is a local-first code intelligence and modernization workbench. It imports allowlisted public GitHub repositories for static analysis, prepares reviewable Python modernization candidates with Gemini and LangGraph, and keeps candidate generation, static checks, runtime verification, approval, and export as separate gates.

## Problem and objectives

Legacy code carries deprecated APIs, security concerns, maintenance cost, and migration risk. Refyn aims to make those issues inspectable before changing source: preserve the imported snapshot, link recommendations to scanner and parser evidence, create an isolated candidate, and require deterministic verification and human approval before verified export.

The repository is frozen to the five-language scope below. Refyn does not install dependencies or run imported build scripts during ingestion or static review.

## Capability matrix

“Tested” describes the evidence currently present in the repository; it does not mean production deployment or behavioral equivalence.

| Language | Structure and symbols | Static and security analysis | Complexity | AI plan and candidate | Deterministic cleanup | Runtime and verified source export |
|---|---|---|---|---|---|---|
| Python | Tree-sitter plus Python AST; functions, classes, imports, locations, and diagnostics. Implemented and fixture-tested. | Ruff, Bandit, and Radon. Real scanners run on controlled source and imported-file checks. | Radon complexity and maintainability metrics. | Full modernization path: structured recommendations and tasks, bounded candidate patches, review and repair routing. | Safe scoped Ruff fixes followed by rescanning. | Python-only runtime protocol and signed evidence gates are implemented. The saved real candidate still has no genuine runner receipt; runtime and verified ZIP remain pending for it. |
| JavaScript / JSX | Tree-sitter structural parsing and symbols. Fixture-tested. | ESLint, Semgrep rules, and scanner availability/status. | Lizard. | Multi-language static-review mode can prepare contextual, validated patches and recommendations. Human review is required. | Python Ruff cleanup does not apply. | Unsupported. No runtime verification or approved source ZIP. |
| TypeScript / TSX | TypeScript/TSX Tree-sitter grammars, symbols, and locations. Fixture-tested. | ESLint with TypeScript ESLint and Semgrep rules. | Lizard. | Multi-language static-review mode; human review required. | No deterministic cleanup stage. | Unsupported. No runtime verification or approved source ZIP. |
| Java | Tree-sitter structural parsing and symbols. Fixture-tested. | PMD and Semgrep rules, with per-tool status. | Lizard. | Multi-language static-review mode; human review required. | No deterministic cleanup stage. | Unsupported. No runtime verification or approved source ZIP. |
| C++ | Tree-sitter parsing for supported source/header extensions. Ambiguous `.h` files are excluded. | Cppcheck and Semgrep rules. Cppcheck is partial without a compilation database and include graph. | Lizard. | Multi-language static-review mode; human review required. | No deterministic cleanup stage. | Unsupported. No runtime verification or approved source ZIP. |

Across languages, missing scanners are reported as unavailable rather than treated as clean. Static checks and syntax parsing do not prove runtime behavior. Non-Python candidate review is not a verified migration.

## Implemented workflow

The five logical roles are Code Analysis, Migration Planning, Test Engineering, Code Transformation, and Verification/Repair Coordination. Deterministic baseline, integrity, scanner, risk and workflow gates control their outputs.

```mermaid
flowchart LR
  Browser[Next.js workspace] --> API[Authenticated FastAPI]
  API --> DB[(SQLite local / PostgreSQL deployment)]
  API --> Worker[Durable background worker]
  Worker --> Import[Allowlisted GitHub snapshot]
  Import --> Parse[Tree-sitter adapters + Python AST]
  Parse --> Scanners[Ruff / Bandit / Radon / language scanners]
  Scanners --> Agents[LangGraph roles; Gemini optional]
  Agents --> Candidate[Hash-bound candidate + frozen tests]
  Candidate --> Static[Deterministic static gates]
  Candidate --> Runner[Reviewed remote Python runner]
  Runner --> Receipt[Signed verification evidence]
  Static --> Review[Revision-specific human review]
  Receipt --> Review
  Review --> Export[Verified ZIP only when required gates pass]
```

Import applies GitHub URL/host checks, repository approval, byte/file/line limits, path validation, symlink rejection and file filtering. Source is retained as an immutable snapshot. Parser results include normalized symbols, byte ranges, lines, diagnostics and syntactic dependency indicators; unresolved references are not described as a complete call graph.

The Python modernization path uses source-sharing consent, scanner-grounded recommendations, task-level risk and dependency checks, deterministic Ruff fixes before contextual transformations, exact-base patch validation and bounded repair. High-risk or authentication-sensitive changes remain manual. Valid empty advice can finish as `NO_CHANGES_REQUIRED`; safe independent tasks may produce a partial candidate while blocked tasks remain visible.

Original files and frozen test bundles are hash-checked. Candidate revisions have SHA-256 identities. Local syntax/compilation evidence is labeled separately from target-runtime results. Runtime verification requires the reviewed restricted Python runner; signed evidence must bind the exact job, original snapshot, candidate revision and test-bundle hashes. Approval is revision-specific. Verified export is blocked until sandbox evidence and approval pass.

### Runtime boundary

Docker Desktop is not required for local analysis or candidate generation. Docker runner and Compose configurations are present, but were not built or executed locally. The signed saved-revision GitHub Actions workflow is configured for the default branch of a **private** repository. The configured GitHub repository is public, so its saved-revision job is not currently eligible to execute. A public Actions build is not a persistent runner API. See [runtime handoff](docs/RUNTIME_RELEASE.md) for the exact reviewed-artifact protocol. No local Windows execution of imported repositories or unreviewed generated code is allowed.

## Technology

- Backend: Python, FastAPI, Pydantic v2, SQLAlchemy, Alembic, SQLite for local development and PostgreSQL for deployment.
- Workflow and provider: LangGraph and Google GenAI SDK with configurable Gemini model, timeout, request/token budgets, bounded retries, sanitized diagnostics and optional tested fallback.
- Code intelligence: Tree-sitter language grammars, Python AST, Ruff, Bandit, Radon, ESLint/TypeScript ESLint, PMD, Cppcheck, Semgrep and Lizard.
- Frontend: Next.js, React, TypeScript, Tailwind CSS, Monaco Editor/Diff Editor, Recharts and Lucide React.
- Runtime evidence: restricted Python runner contract, GitHub Actions, SHA-256 manifests, signed receipts and revision-scoped approval.

## Repository layout

```text
backend/refyn/       API, persistence, ingestion, parsers, scanners, agents and verification
frontend/            Next.js workspace and browser tests
runner/              Isolated Python runner image definition
benchmarks/          Curated Python fixtures, harness and recorded results
tests/               Backend, security, integration and contract tests
docs/                API, security, runtime, benchmark and traceability documentation
.github/workflows/   Backend, console, scanner and remote-container workflows
```

## Windows installation and startup

Prerequisites: Git, Python 3.12 or newer, and Node.js 20.9 or newer. From a VS Code terminal at the repository root:

```bat
setup.bat
start.bat
```

Open [http://localhost:3000](http://localhost:3000). `setup.bat` reuses the existing virtual environment, frontend dependencies, `.env`, token and database settings; on a clean setup it creates a local operator and defaults to SQLite. Review `.env.example` for the full configuration contract. `DATABASE_URL=sqlite:///./refyn-dev.sqlite3` is suitable for a fresh local setup. Existing Supabase/PostgreSQL credentials are retained; SQLite uses one development worker and does not provide PostgreSQL's job-claim concurrency guarantees. Do not paste credentials into source control or this document.

Use `token.bat` under the Windows user account that created the DPAPI-protected token, then paste it into the console's **Access token** field. The application keeps the bearer token in an eight-hour HttpOnly browser session. The token is generated by setup; this repository does not publish a shared token. Set `GEMINI_API_KEY` privately in `.env` for live AI modernization. Static analysis works without it; no Gemini calls are needed for startup.

For individual VS Code terminals, after setup and migration, run:

```powershell
.\start.ps1 Api
.\start.ps1 Worker
.\start.ps1 Frontend
```

The batch lifecycle commands are `status.bat`, `restart.bat`, and `stop.bat`. Launcher logs and PID records are under the ignored `.refyn-local` directory. A working configured database is required for readiness. In the final read-only check, the API, frontend, worker, PostgreSQL connection, and scanner inventory were ready. `start.bat` recognized and reused those running services without opening another browser window.

## Using Refyn

1. Open **Repositories** and preflight a public GitHub URL. Import requires an allowlisted repository or explicit operator approval for static analysis.
2. Explore files, source, parser symbols, scanner findings and per-tool coverage.
3. Start Python modernization or multi-language static review. Source is sent to Gemini only when the run explicitly grants source-sharing consent and valid provider credentials are configured.
4. Inspect the ordered migration tasks, risk decisions, candidate diff, scanner deltas and verification evidence.
5. Use Python runtime verification only through the reviewed remote runner. Review and approve the exact `SANDBOX_VERIFIED` revision before verified export.

The workspace also exposes migration plan, agent workflow, activity/history, verification, reports, settings and the Python and five-language benchmark views. Statuses distinguish no changes, partial/static review, manual review, provider failure, pending runtime, failed verification, cancellation and completed release gates.

## API and configuration

The authenticated FastAPI service is under `/api/v1`. Health endpoints are `/api/v1/health/live` and `/api/v1/health/ready`. Import, project files/analysis/symbols/dependencies, findings, plans, jobs/events, diffs, verification, approvals and exports are owner-scoped. See [API reference](docs/API.md) for request and response details.

Important settings include `DATABASE_URL`, `REFYN_TOKEN_OWNERS`, `REFYN_APPROVED_REPOS`, `WORKSPACE_ROOT`, `MAX_REPO_BYTES`, `MAX_FILES`, `MAX_LINES`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_TIMEOUT`, `LLM_TOKEN_BUDGET`, and the explicit runner settings. `.env.example` contains placeholders only. Runtime verification defaults to `pending`; do not set a local backend to admit imported repositories.

## Tests and quality checks

From Windows PowerShell at the root:

```powershell
.\.venv\Scripts\python.exe -W error::DeprecationWarning -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m ruff check backend tests benchmarks/run.py benchmarks/probe.py benchmarks/static_languages.py
.\.venv\Scripts\python.exe -m bandit -q -r backend
npm --prefix frontend run lint
npm --prefix frontend run typecheck
node --test frontend/tests/check-upstream.mjs
npm --prefix frontend run build
```

Browser checks use Playwright and an isolated API fixture; see [API and local operations](docs/API.md) for the commands and browser prerequisites. PostgreSQL service tests, container builds, remote GitHub Actions, genuine runtime receipts and restore drills require their separate infrastructure and must not be counted as locally passed.

## Recorded benchmark evidence

The published Python benchmark contains 22 curated fixtures with independent held-out tests. Its recorded Ruff-only arm completed static evaluation of all 22, resolved 13 selected findings, introduced no high-severity Bandit findings, and recorded zero aggregate Radon complexity and maintainability delta. The published comparison records 15.108 seconds for that Ruff arm. A separate later zero-budget offline replay reproduced all 22 Ruff candidate hashes and static metrics in 19.980 seconds with zero provider calls and zero tokens; these are distinct runs. Neither is runtime verification.

The direct Gemini arm recorded one fresh request that was blocked by HTTP 429 quota exhaustion. The Refyn hybrid arm recorded no request after the shared provider budget stopped. Runtime, held-out execution, regression pass rate, verified migration success and repair success remain pending; no cross-arm uplift is established. See [raw Python comparison](benchmarks/results/raw.json), [readable comparison](benchmarks/results/comparison.md) and [benchmark methodology](docs/BENCHMARKS.md).

The five-language static benchmark used five manually authored source pairs. It detected all five languages and seeded findings; 28 scanner checks completed and two Cppcheck checks were partial without build data. Its per-tool resolution/introduced counts are reported in [the five-language artifact](benchmarks/results/multilanguage-static.json). These scanner results do not demonstrate behavioral equivalence.

## Security, limitations and release status

Repository source and documentation are untrusted prompt data. Imported code is not executed on Windows. Scanner executables are controlled and timed; repository-defined build configuration and shell commands are not used. Source-sharing, bounded context, owner-scoped access, patch path and common-base validation, immutable originals/tests, artifact hashes, signed evidence and export/approval gates are enforced. Read [security controls and residual risks](docs/SECURITY.md).

This is a local-development release, not a production deployment certification. The saved Python revision has genuine baseline and candidate runtime receipts, owner approval and a verified ZIP. Direct/live AI comparison is quota-blocked, PostgreSQL service reachability is verified but a dedicated integration/restore run is pending, and Docker images have not been built locally. Multi-language transformations are review-only. No `LICENSE` file is present.

Read the [requirements traceability matrix](docs/REQUIREMENTS_TRACEABILITY.md), [implementation status](IMPLEMENTATION_STATUS.md), [final release report](docs/RELEASE_REPORT.md), [security guide](docs/SECURITY.md), and [runtime instructions](docs/RUNTIME_RELEASE.md).

The first approved saved-revision Docker run compiled on Python 3.10 and 3.12. The baseline passed 27/27 tests and the candidate passed 26/27. Both measured 100% statement and branch coverage. Refyn authenticated the receipt and blocked export. The repaired candidate received separate execution approval. See the [runtime record](docs/RUNTIME_RELEASE.md).

The repaired revision subsequently passed restricted Docker verification on Python 3.10 and 3.12. Both compiled and passed 27/27 tests with 100% statement and branch coverage. Refyn authenticated the signed receipt and recorded SANDBOX_VERIFIED. The owner approved the exact revision and Refyn exported a ZIP with SHA-256 `70951bd1cecae0be5bdb307ec7b319f162b3aa8aaf11f540779d0e329e37d5f5`. Its source files matched the approved candidate, and archive inspection found no credential or unrelated entries.
