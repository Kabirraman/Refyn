# Refyn security review

## Scope and release decision

Reviewed the FastAPI routes, SQLAlchemy queries, authentication middleware, ingestion primitives, Next.js console and proxy configuration, tests and deployment inventory. Current functionality covers project and job metadata. Keep access restricted. No production runner, verified revision store or approved archive service exists.

| Surface | Current control and evidence | Residual risk or release prerequisite |
|---|---|---|
| Docker and arbitrary execution | Docker execution is opt-in and requires an exact operator review record for project identity, runtime, source and test hashes. The Docker daemon socket is restricted to the dedicated Linux worker. The API and execution container receive no socket. | No container isolation has been exercised. The runner specifies digest selection, network isolation, non-root execution, read-only root, bounded scratch, capability removal and resource limits. Validate enforcement and cancellation in remote infrastructure before deployment. |
| SSRF | Approved GitHub URL helper enforces HTTPS, exact host and operator repository allowlist. The frontend proxy uses an operator-configured origin. Remote plaintext, embedded credentials, paths and query parameters are rejected. | Operators control the upstream and must trust its hostname, DNS and certificate. No clone service exists. Enforce protocol restrictions and disable redirects, credential helpers, filters and submodules when implementing import. |
| Path traversal and symlinks | Relative-path validation rejects traversal, reserved names, alternate streams, excessive depth and component length. Digest validation rejects colliding paths. Git entry admission rejects symbolic links, submodules and non-regular modes. | Git mode validation is a helper. No importer consumes it yet. A lexical check cannot secure a live checkout against reparse points, hard links or concurrent swaps. Materialize approved blobs in a private directory and test the actual filesystem boundary before release. |
| Prompt injection | No model invocation or prompt-to-command path exists. React escapes rendered project and stage text. | Require explicit consent, secret scanning, bounded structured output, path validation and an immutable test bundle before connecting a provider. |
| Authentication and ownership | API accepts one bearer header, matches an operator-issued token digest and scopes project, history and export lookups by authenticated owner. Cross-owner requests receive 404. | Tokens are reusable until operator rotation. Frontend-facing TLS termination, rate limiting, expiry and rotation in deployment require verification. |
| Browser and secrets | Token lives in React memory. API responses disable caching. Proxy rejects credentials in its URL. Response policy denies framing and object embedding and suppresses referrers. | Same-origin script execution could read a token. CSP currently lacks a nonce-based script policy. Restrict access to env configuration and ensure proxy logs redact Authorization. Never place real tokens in browser test fixtures. |
| Resource exhaustion | History query is capped at 50 records, imports have path admission limits, job polling waits for each preceding request. | Project list is unpaginated. Public readiness queries the database. Request limits, per-owner quotas, bounded checkout/scan memory, rate limits and per-job deadlines require integration and load testing. Snapshot digest accepts an already-materialized map and does not bound upstream reads. |
| Candidate integrity and approval | Snapshot names and bytes affect SHA-256. The export route queries the owning project and never releases bytes on the basis of job status. | Implement immutable original/candidate manifests, revision-bound test and verification records, transactional approval, secret exclusion and a bounded archive built from the same verified bytes. Recheck hashes and authorization when streaming begins. |

## Export evidence

The endpoint returns 401 without credentials, 404 for another owner's job and 409 for jobs lacking release evidence. Integration tests seed failed, cancelled, rejected, interrupted, running, analysis-only and verified jobs in SQLite. They also seed APPROVED and EXPORTED rows without backing evidence and submit an approval query parameter. All owner requests receive JSON conflicts without an attachment. There is intentionally no successful export path in this version. Positive approved-export, tamper-after-approval, concurrency and PostgreSQL transaction tests remain release gates.

## Reproduction

Run the backend unittest suite from the repository root. Run node --test tests/check-upstream.mjs and npm run build from frontend. These checks exercise application code and configuration. Production TLS, provider settings, Linux isolation and deployed infrastructure require separate evidence.

## Bandit finding dispositions

The CI command remains `python -m bandit -q -r backend` with its default exit status. The application scans imported source with `--ignore-nosec` because repository comments are untrusted. CI still honors the individually reviewed annotations below.

| Finding | Site | Disposition and rationale |
|---|---|---|
| B404 | `agents.py` import | Suppressed for the reviewed Ruff fix call below. |
| B404 | `repository.py` import | Suppressed for the reviewed bare clone helper below. |
| B404 | `runners.py` import | Suppressed for the three reviewed execution and cleanup calls below. |
| B404 | `scanners.py` import | Suppressed for the reviewed static scanner call below. |
| B603 | `agents.py`, `ruff_fix` | Hardened and suppressed. The running interpreter uses isolated module loading, fixed Ruff flags, two allowlisted rule selections and a private scratch file. The child receives an allowlisted environment, closed stdin, and a 30-second timeout. |
| B603 | `repository.py`, `clone` | Hardened and suppressed. The fixed isolated helper gets a canonical, approved GitHub HTTPS URL. Git is selected from absolute operator PATH entries. The clone uses a public DNS pin, TLS verification, HTTPS-only transport, disabled redirects, proxies and credentials, and a bare repository with an empty template. The worker enforces time and disk budgets and reads objects through native Git with system and global configuration disabled. No checkout hooks, filters or submodules run. |
| B603 | `runners.py`, Docker start | Hardened and suppressed. The local daemon receives a fixed executable path, fresh client configuration, a digest-pinned image, reviewed source and test hashes, and fixed arguments. A private parent directory protects host files. The mount is read-only with a validated path. The container has no network, a non-root UID, read-only root, dropped capabilities, no privilege gain and CPU, memory, PID and execution limits. |
| B603 | `runners.py`, Docker cleanup | Hardened and suppressed. The same local Docker executable and isolated client configuration remove only the service-generated container name. Cleanup has a 10-second timeout. |
| B603 | `runners.py`, trusted local probe | Hardened and suppressed. Opt-in execution requires exact operator-reviewed hashes and an absolute operator-selected interpreter. Windows requires an executable, which avoids implicit batch-file shell handling. The fixed probe uses isolated Python, a private workspace, an allowlisted environment and process-tree timeout cleanup. This mode grants development evidence only. |
| B603 | `scanners.py`, Ruff and Bandit | Hardened and suppressed. The child uses the running interpreter in isolated mode with two application-defined modules and fixed arguments, a private neutral file, an allowlisted environment, closed stdin and a 30-second timeout. Radon runs in-process as a static analyzer. |
| B311 | `gemini.py`, retry jitter | Suppressed. The value varies retry timing only. It has no role in credentials, signatures, or trust decisions. |
| B108 | `runners.py`, Docker scratch | Suppressed. `/tmp` is a mount target inside each container. The separate tmpfs is capped at 64 MiB with `nosuid,nodev,noexec` and a sticky directory. Host scratch uses `TemporaryDirectory`. |

All six subprocess calls explicitly disable shell execution. The service administrator controls its interpreter, installed tools and system executable directories. Live Docker enforcement and GitHub Actions results still require remote execution.

## Product integration audit

The import preflight canonicalizes the URL and validates the scope without cloning or granting approval. The worker still enforces HTTPS, public DNS pinning, clone and index limits, native Git object validation, and owner approval. The browser displays recorded scan coverage, including failed and missing scans, and separates static findings and model suggestions.

Settings and status.bat expose package discovery and versions without paths or secret values. Scanner installation status and recorded scan completion are separate. The restricted runner, signed receipts, byte integrity, frozen tests, approval and ZIP gates continue to protect the runtime path. Windows launcher validation used an isolated SQLite database, scoped process records and dedicated loopback ports. Hosted CI and genuine runtime isolation require external evidence.

Finalization Part 2 reviewed URL allowlists, DNS pinning, redirect controls, path and symlink admission, isolated scanner configuration, scoped provider context, owner checks, candidate and test hashes, signed receipts and revision-specific export. Multi-language review now treats a newly introduced non-security scanner error as a failed static gate. Warnings remain visible and Cppcheck coverage summaries remain separate from findings. Imported build commands and dependencies are outside the scanner execution path.

## Finalization Part 4 audit

The final source review and regression suite did not identify a new confirmed vulnerability. The tracked tree excludes the active `.env`, local databases, virtual environments, workspaces, review packages and runtime artifacts. A value-suppressed scan of Git history found no Google API key, GitHub token, JWT-shaped service key, or private-key header pattern. The untracked `bandit-report.json` was left untouched and excluded from changes. The strict `python -m bandit -q -r backend` gate passed; its existing narrow, individually justified suppressions remain documented above.

The live local application was checked read-only with its existing DPAPI operator token. PostgreSQL readiness, owner-scoped API access, worker heartbeat and scanner availability succeeded. No saved candidate, original snapshot, frozen test bundle, approval, or production export was changed. The full backend suite exercises signature and revision/export denial paths with simulated runner evidence; those tests are contract evidence, not genuine container verification.

Residual boundaries remain: imported and unreviewed code is not executed on Windows; only the Python path can enter the restricted runtime protocol; multi-language candidates remain human-review-only; local compile and scanner success are not sandbox evidence. The saved-revision Actions workflow requires a private repository while the configured GitHub origin is public. No Docker image build, Actions container run, live Gemini call, or saved-candidate runtime receipt was performed in this audit. These limits continue to block verified export and production deployment claims.
