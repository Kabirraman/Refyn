# Refyn

Refyn imports allowlisted public GitHub repositories, indexes Python, JavaScript, TypeScript and TSX, Java and C++, and prepares Python 3.12 migration candidates with Gemini and LangGraph. The web console shows original source, scanner findings, migration plans, candidate diffs and verification evidence.

## Windows local development

Install Git, Python 3.12 or newer, and Node.js 20.9 or newer. In a VS Code Command Prompt terminal opened at the repository root, run:

~~~bat
setup.bat
start.bat
~~~

Setup checks dependencies, preserves existing .env settings and credentials, and applies migrations. A fresh checkout defaults to SQLite. An existing Supabase URL stays in use. Session-pooler URLs are suitable for local development when a direct PostgreSQL host is unreachable. start.bat checks the configured database, applies pending migrations, starts the API, worker and frontend, and opens [the local console](http://localhost:3000) once they are ready.

| Command | Purpose |
|---|---|
| stop.bat | Stop the API, worker and frontend owned by the launcher |
| restart.bat | Restart the tracked services and recheck readiness |
| status.bat | Show API, frontend, worker, database, Gemini configuration and verification status |
| token.bat | Copy the setup-generated operator token from Windows user-encrypted storage |

Run token.bat under the Windows account that provisioned the token, then paste into **Access token** on the first visit. The browser keeps an eight-hour HttpOnly session. Use **Disconnect** to clear it. Clear the clipboard after pasting if it is shared or synced. Existing externally provisioned tokens still work.

Import https://github.com/pypa/sampleproject, or enter another public GitHub repository and check **Approve this repository for static analysis only**. Approval is stored per operator. It permits repository import and analysis. Runtime execution requires its own runner policy and exact review.

Set GEMINI_API_KEY privately in .env and run restart.bat for live modernization. Static analysis works without it. Runtime verification defaults to pending. SQLite supports one worker.

Startup logs are under .refyn-local. Free ports 8000 and 3000 before starting, including services previously launched individually. start.bat refuses occupied ports. For foreground debugging, use .\start.ps1 Api, .\start.ps1 Worker, and .\start.ps1 Frontend in separate PowerShell terminals after migration. PowerShell users can invoke CMD wrappers with .\start.bat.

## Verification and deployment

The default execution mode leaves runtime verification pending. A trusted local run requires operator review of the exact project, candidate and test bundle. Production ZIP export requires sandbox evidence and approval of the exact revision.

Windows can connect to a dedicated Codespaces Docker runner through a private GitHub CLI tunnel. Request verification on the saved revision to reuse the frozen tests and skip Gemini. Compose defaults to pending runtime verification. See [Codespaces and remote verification](docs/CODESPACES.md#connect-a-windows-app-to-the-codespaces-runner) for setup and testing.

For batch verification with GitHub Actions, use the [saved-revision runtime release guide](docs/RUNTIME_RELEASE.md). It covers preparing the exact reviewed inputs, downloading signed runtime evidence, resuming the existing Windows job and releasing its approved ZIP.

The Benchmarks page shows the recorded 22-fixture comparison and lets you download the raw JSON. Run `python -m benchmarks.run --max-requests 0` from the repository root to evaluate Ruff and replay any valid local provider cache without spending quota. Set a positive request budget for live Gemini calls. Runtime evidence requires exact fixture review and a restricted runner. [Benchmark methodology and commands](docs/BENCHMARKS.md) · [Recorded comparison](benchmarks/results/comparison.md).

See [API and local operations](docs/API.md), [requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md) and [implementation status](IMPLEMENTATION_STATUS.md).

## Multi-language static analysis

Imports default to 50 MiB for the clone and repository inventory, 300 indexed source files and 30,000 indexed lines. Configure MAX_CLONE_BYTES, MAX_REPO_BYTES, MAX_FILES and MAX_LINES separately. The AI context has its own REFYN_CONTEXT_BYTES limit. Existing explicit local limits remain in effect. Analysis scope can include directories, exact files and selected languages. A failed import can be retried from its repository page. The retry creates a fresh job while retaining the original history.

Windows setup uses the checked-in Node lockfile for ESLint and TypeScript ESLint. It provisions pinned Lizard in the application virtual environment, downloads checksum-verified PMD and Cppcheck into the ignored Refyn scanner directory, and creates a separate locked environment for Semgrep. Java is required to run PMD. Scanner failures and missing dependencies appear in the per-file status.

| Language | Structural analysis | Lint and security | Complexity | Modernization and runtime |
|---|---|---|---|---|
| Python | Tree-sitter and Python AST | Ruff and Bandit | Radon complexity and maintainability | Python workflow and existing reviewed runners |
| JavaScript and JSX | Tree-sitter | ESLint and local Semgrep rules | Lizard | Analysis only |
| TypeScript and TSX | Tree-sitter | ESLint, TypeScript ESLint and local Semgrep rules | Lizard | Analysis only |
| Java | Tree-sitter | PMD and local Semgrep rules | Lizard | Analysis only |
| C++ | Tree-sitter | Cppcheck and local Semgrep rules | Lizard | Analysis only |

Java and TypeScript use source-level checks. Cppcheck reports PARTIAL when it runs without a compilation database and project include paths. The portable Linux backend can use operator-configured executables, and scanner dependencies missing from a container remain UNAVAILABLE. Refyn only passes individual source files to its configured scanners. It never runs imported builds, package scripts or scanner configurations.

## Language-aware modernization

The repository overview offers Python modernization and Multi-language static review. Both modes require explicit consent to send scoped source to Gemini. Python modernization keeps its existing reviewed runtime and release gates. Multi-language static review accepts a mixed repository and produces a revision for human inspection. Runs with an eligible revision end in Static Review Ready or Partial Modernization. A plan that requires human changes ends in Manual Review Required. Runtime verification and approved export are unavailable in that mode.

| Language | Candidate transformation in static review | Static checks | Runtime evidence for this phase |
|---|---|---|---|
| Python | Safe Ruff fixes and contextual patches | Tree-sitter, Ruff, Bandit, Radon | Existing Python runtime path tested with simulated receipts |
| JavaScript | Contextual, exact-match edits | Tree-sitter, ESLint, Lizard and Semgrep | Unsupported |
| TypeScript and TSX | Contextual, exact-match edits | Tree-sitter, TypeScript ESLint, Lizard and Semgrep | Unsupported |
| Java | Contextual, exact-match edits | Tree-sitter, PMD, Lizard and Semgrep | Unsupported |
| C++ | Contextual, exact-match edits | Tree-sitter, Cppcheck, Lizard and Semgrep | Unsupported |

Mixed-language review records structured test recommendations for manual use. It preserves existing test bytes and produces no executable test artifacts. Static comparisons can be partial when tool coverage differs or a scanner is missing. The workflow blocks high-risk transformations and records scanner findings separately from model recommendations.

## Architecture and verification

The Next.js console talks to an authenticated FastAPI service and background worker backed by SQLite or PostgreSQL. The worker clones approved GitHub repositories into bounded scratch space, preserves the original bytes, and sends source files through Tree-sitter and language-specific scanners. With explicit consent, Gemini returns structured advice and patches through the shared LangGraph workflow. Static review shows checked source differences and never invokes a runtime.

Python execution requires an exactly reviewed artifact and an approved isolated runner. Signed runtime evidence binds the job, original revision, candidate and frozen tests. Verified export rechecks that evidence and exact revision approval. [Security controls](docs/SECURITY.md) · [API reference](docs/API.md).

Run checks from the repository root using the Windows virtual environment:

~~~powershell
.\.venv\Scripts\python.exe -W error::DeprecationWarning -m unittest discover -s tests
.\.venv\Scripts\python.exe -m ruff check backend tests benchmarks/static_languages.py
.\.venv\Scripts\python.exe -m bandit -q -r backend
.\.venv\Scripts\python.exe -m benchmarks.static_languages --output .refyn-local/static-benchmark.json
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
~~~

The five-language benchmark runs hand-authored source pairs through local scanners. It detected all five languages and all five seeded findings. It recorded 28 completed and two partial scanner checks. Benchmark results by language, tool and latency are shown alongside the separate Python comparison. [Release report](docs/RELEASE_REPORT.md) · [SRS addendum](docs/SRS_ADDENDUM.md).

Multi-language plans retain high-risk tasks and their evidence for manual review. Independent eligible tasks can produce a static review candidate. Tasks that require a blocked prerequisite, or share a file that requires manual review, stay visible with a reason. A plan with no eligible changes ends as Manual Review Required. Existing high-risk transformation failures can resume from the saved checkpoint.

Finding comparisons retain unchanged ESLint and Cppcheck declaration findings when another part of the same line changes. Cppcheck checker summaries appear in the benchmark JSON as scanner notes, and the single-file C++ scan remains partial. Multi-language candidate review blocks new scanner errors and preserves genuine warnings for review.

Saved Python candidates can be verified through manually dispatched GitHub Actions on an approved private Refyn repository. The Windows app imports signed evidence for the exact revision, then requires revision-specific approval before verified ZIP export. The public Refyn origin supports code collaboration. See [the runtime handoff](docs/RUNTIME_RELEASE.md) for the private execution prerequisites.
