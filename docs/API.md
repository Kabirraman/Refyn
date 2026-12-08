# API authentication

Install backend/requirements.txt in the application virtual environment. Set DATABASE_URL to the SQLAlchemy database URL. Supply REFYN_TOKEN_OWNERS through the operator secret store as a JSON object mapping lowercase SHA-256 token digests to stable owner IDs. Generate each bearer token with Python secrets.token_urlsafe(32), hash its ASCII bytes and deliver the original token privately to its owner. Restart API workers after rotating tokens. Use HTTPS for all remote requests.

Start the service with uvicorn backend.refyn.api:create_app --factory. GET /api/v1/health/live is public. Send the token in the Authorization header using the Bearer scheme for GET /api/v1/projects and GET /api/v1/projects/{id}. Both routes require the projects table. The integration tests create it in a temporary database. Use python -m alembic upgrade head against an empty database before starting the console.

GET /api/v1/health/ready checks database access to the project and job schemas. A missing table or database failure returns 503. The probe covers the project API only. Authenticated callers can retrieve the generated schema at GET /api/v1/openapi.json. Responses include X-Request-ID.

## Project console

From frontend run npm ci, npm run build and npm start. The server-side rewrite forwards /api/v1 to REFYN_API_ORIGIN (default http://127.0.0.1:8000). Configure that trusted origin before building. Supply an operator token in the password field. The client keeps the token in memory until disconnect or reload.

The console reads GET /api/v1/projects and polls GET /api/v1/projects/{id}/jobs every five seconds. History returns the latest 50 persisted records for an owned project. Provision the jobs schema before enabling this view. Job submission and execution are pending.

To reproduce the browser checks with an isolated test database, run the browser_fixture module from tests with the repository root on PYTHONPATH, start the production frontend on port 3000 and run npx playwright test inside frontend. Set BROWSER_CHANNEL=msedge for installed Edge.

## Repository import and analysis

Using the existing application virtual environment, install backend/requirements.txt and run python -m alembic upgrade head on the same DATABASE_URL used by the API. Set REFYN_APPROVED_REPOS to comma-separated GitHub owner/repository names and WORKSPACE_ROOT to a private local directory shared by the API and worker. Start python -m backend.refyn.worker alongside Uvicorn. Use --once to process one pending request. SQLite is supported for this phase.

POST /api/v1/projects accepts {"repository_url":"https://github.com/OWNER/REPO"} and returns 202 with project_id and job_id. GET /api/v1/jobs/{id} exposes QUEUED, IMPORTING, ANALYZING, ANALYZED or FAILED. One active import per owner is allowed.

- GET /api/v1/projects/{id}/files lists source paths, languages and hashes. Add a path query parameter to read hash-checked source.
- GET /api/v1/projects/{id}/analysis returns commit SHA, source manifest hash, versioned syntax trees, Python AST supplements, diagnostics, scanner results and file-level metrics. An optional path selects a single file.
- GET /api/v1/projects/{id}/symbols and /dependencies accept language, offset and limit. Entries include zero-based byte offsets and one-based lines and UTF-16 editor columns. Dependency targets are unresolved syntactic indicators.
- GET /api/v1/jobs/{id}/findings returns scanner and parser findings plus scanner completion status. A malformed module can still have persisted parser diagnostics when a scanner failure marks the job failed.

Extensions are .py, .js/.jsx, .ts/.tsx, .java, and .cc/.cpp/.cxx/.hpp. Ambiguous .h files are omitted. The snapshot contains supported UTF-8 source. Other regular files count toward checkout size but are excluded from analysis. The worker uses a bare clone and does not install dependencies or execute imported modules.

## Python modernization agents

Apply Alembic revision 0004_human_review with python -m alembic upgrade head. New imports retain a private, hash-bound inventory of all admitted regular file contents; the analysis API continues to show supported source files only. Projects imported before this revision need a new import for modernization so that non-Python files can be preserved.

Set GEMINI_API_KEY for the worker, optionally override GEMINI_MODEL, and start python -m backend.refyn.worker. The default model is gemini-3.5-flash-lite. POST /api/v1/projects/{id}/runs with {"mode":"modernization","allow_provider_source":true} authorizes sending selected Python source and analysis evidence for that run. Poll GET /api/v1/jobs/{id}, GET /api/v1/jobs/{id}/plan or GET /api/v1/jobs/{id}/workflow using the same owner token. Workflow checkpoints include role outputs, failure codes, recorded token counts when supplied by Gemini and per-call latency. Treat checkpoint and artifact storage as private source data.

LLM_TIMEOUT is the per-request timeout in seconds. LLM_TOKEN_BUDGET caps per-run usage using a conservative admission reservation, charged at the reservation amount on missing usage. REFYN_CONTEXT_BYTES bounds each structured request including its schema. Oversized requests fail explicitly. Suspected secrets block submission of that context. Screening is heuristic. Generated recommendations reference specific lines and evidence IDs from the imported snapshot.

With the default REFYN_EXECUTION_BACKEND=pending, Refyn can create a separate static Python candidate. The workflow records the proposed test bundle hash, candidate revision ID, bounded diff, actual candidate scans and VERIFICATION_PENDING with a null runtime receipt. Runtime failure after execution is a different outcome. A failed baseline blocks promotion. Only the worker supplies verification evidence.

Use the owner-scoped routes below with the /api/v1 prefix:

| Method and route | Action |
|---|---|
| GET /jobs/{id}/diff | Read the latest candidate revision ID, content hash and bounded unified diff. |
| GET /jobs/{id}/verification | Read verification_status, the frozen bundle manifest, revision hashes, diff, scanner comparisons, runtime receipts, failure evidence and attempt history. PENDING awaits runtime evidence. BLOCKED identifies an execution prerequisite. FAILED records a failed gate. LOCAL_DEVELOPMENT_PASSED records reviewed local evidence. SANDBOX_VERIFIED requires sandbox receipts. |
| GET /jobs/{id}/events | Read durable workflow transitions in event order. |
| POST /jobs/{id}/cancel | Cancel queued, active or verification-pending work. Worker checkpoints cannot overwrite cancellation. |
| POST /jobs/{id}/verify | Queue verification of the exact pending snapshot. The worker reloads the bundle and candidate from disk, checks hashes and establishes a baseline. |
| POST /jobs/{id}/approval | Send a decision of approve or reject and the exact revision_id from the workflow. Supply explanation when approving a complexity increase. Only SANDBOX_VERIFIED jobs are eligible. |
| GET /jobs/{id}/export | Download the approved source ZIP, manifest and verification summary. Integrity, ownership and approval are rechecked on each download. |

The worker marks a stale active run FAILED with stage INTERRUPTED after its lease expires. The owner may submit a new run. Queued jobs survive restart. Verification-only resumption reuses the original attempt and frozen test hashes; repeated downloads do not repeat approval. Existing runs from before revision-specific evidence may require a fresh run.

For development fixtures only, TrustedLocalRunner requires both REFYN_EXECUTION_BACKEND=trusted_local and REFYN_TRUSTED_LOCAL_ENABLED=1. REFYN_REVIEWED_FIXTURES must identify an operator-controlled absolute JSON file outside the workspace artifact directory. Each record requires project_id, owner, repository_url, original_hash, revision_hash, bundle_hash, runtime, reviewed_by, project_owned=true and manually_reviewed=true. Review every byte before recording its hashes. Baseline and candidate require separate entries for their respective runtime and revision. Requests and model output cannot grant local review. Configure absolute REFYN_FIXTURE_PYTHON_310 and REFYN_FIXTURE_PYTHON_312 interpreter paths with pytest 8.3.5 and coverage 7.8.2 installed. REFYN_FIXTURE_TIMEOUT defaults to 120 seconds. A fixed subprocess runs only matched inputs in a disposable directory; it does not provide hostile-code isolation. Leave the local backend disabled for imported third-party code.

The docker backend validates REFYN_DOCKER_CONFIG with endpoint, digest-qualified baseline_image and target_image, and a timeout_seconds setting up to 120. Its execution interface currently returns docker_execution_deferred.

## Windows local development

Install backend requirements in .venv and run npm ci under frontend. Copy .env.example to .env and set DATABASE_URL=sqlite:///./refyn-dev.sqlite3, the operator token digest mapping, the GitHub allowlist and any Gemini configuration. The PowerShell launcher reads unquoted KEY=value lines and gives pre-existing environment variables precedence.

Run these commands from the repository root, in separate PowerShell terminals after migration:

~~~powershell
.scriptsdev.ps1 Migrate
.scriptsdev.ps1 Api
.scriptsdev.ps1 Worker
.scriptsdev.ps1 Frontend
~~~

For deployment use an environment-provided PostgreSQL URL and migrate before starting services. PostgreSQL claim transactions lock job rows with SKIP LOCKED. SQLite uses a single CLI worker with a database-file-specific process guard. Both persist claim timestamps and recover expired jobs to an interrupted failure state. An interrupted modernization can be submitted as a new run.

DELETE /api/v1/projects/{id} hides the owner project and its job resources and records an audit event. Active jobs must finish or be cancelled first. Run the Purge launcher command to remove deleted-project workspace files once REFYN_DELETED_WORKSPACE_DAYS has elapsed. Database history is retained. Run retention periodically under the same trusted workspace configuration as the worker.

Use Settings to select the model for this browser's new modernization runs and retries. Saving a selection tests a small structured response against Gemini without sending source. Each run records its selected model. Retrying a failed run creates a fresh job under the same project after explicit source consent. Its original job and evidence remain available.

A completed analysis may return NO_CHANGES_REQUIRED when Gemini returns valid empty advice and Ruff has no applicable safe modernization fixes. This is a terminal success with verification status NOT_REQUIRED and no candidate. Workflow checkpoints expose numeric analysis evidence counts without copying provider response bodies. Previously failed runs retain their history and can be retried.

Provider retries default to three primary attempts with exponential jitter, honoring Retry-After within the configured retry and job budgets. LLM_TIMEOUT defaults to 120 seconds per request. LLM_MAX_ATTEMPTS and LLM_MAX_BACKOFF configure bounds. A daily or zero-limit quota is reported separately. Settings tests exactly the selected model without fallback. To enable one fallback attempt after transient primary failures, test a compatible fallback model in Settings and set GEMINI_FALLBACK_MODEL and GEMINI_FALLBACK_TESTED=1 in the service environment. Restart services after changing these values.

POST /api/v1/jobs/{id}/resume queues an owner-scoped failed run when it has a recoverable provider failure and a compatible checkpoint. Successful stages, published evidence and cumulative provider accounting are retained. Verification remains subject to the same runtime and approval policies.

Resume normally keeps the model pinned to the run, even if GEMINI_MODEL changes later. The Resume Run form can explicitly select the service model for the remaining stages. Previous attempts retain their original model and results. Refyn records HTTP status, a recognized RPC status, exception class and allowlisted diagnostics. It never stores or returns the raw Gemini error body.

## Multi-language candidate review

POST /api/v1/projects/{project_id}/runs accepts mode modernization for the existing Python workflow or multilanguage for static review. Both require allow_provider_source=true. Source inputs come from the stored authorized import scope. Migration 0010_modernization_mode preserves modernization as the default for existing runs.

The owner-scoped workflow response includes mode, capabilities and checkpoints. The plan returns language, evidence locations, scanner references, rationale, expected effect, validation scenarios and runtime availability. The comparison endpoint reports the changed file language for editor selection. Verification includes tree_sitter_checks, static_status, candidate_integrity, test_recommendations and runtime_supported. A static-review job has no execution receipt and cannot be sent to runtime, approved for production, or released through the ZIP endpoint.

## Product integration endpoints

POST /api/v1/imports/preflight validates the owner request's GitHub URL and analysis scope and returns configured limits. It does not contact GitHub. Observed counts come from the import worker and appear on the project analysis snapshot.

GET /api/v1/workspace/settings returns scanner_inventory with secret-free installed or unavailable status and known versions. Individual scan results still report completion and limitations. GET /api/v1/benchmarks/static-languages returns the measured five-language static artifact. The existing Python benchmark routes remain separate.
