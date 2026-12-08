# Refyn multi-language release report

## Release decision

Local development and static candidate review are supported. Hosted execution, production deployment, live Gemini comparison and genuine sandbox regression evidence remain open release gates.

## Measured static analysis

Five hand-authored source pairs were run with Windows scanners. All five language classifications, all five seeded findings and all five candidate syntax checks passed. Across original and candidate scans, 28 scanner checks completed and two Cppcheck checks reported partial coverage without build data. The counts below reflect individual tool comparisons, including findings introduced by the reviewed static example. They do not imply behavioral equivalence.

| Language | Detection target | Resolved / introduced for target scanner | Complexity change | Elapsed |
|---|---|---:|---:|---:|
| Python | Ruff UP006 | 2 / 0 | 0 Radon | 1.926 s |
| JavaScript | ESLint no-var | 2 / 1 | 0 Lizard | 13.853 s |
| TypeScript | TypeScript ESLint no-unused-vars | 1 / 0 | 0 Lizard | 13.519 s |
| Java | PMD UnusedLocalVariable | 1 / 0 | 0 Lizard | 17.649 s |
| C++ | Cppcheck arrayIndexOutOfBounds | 3 / 2 | 0 Lizard | 14.926 s |

The saved result includes per-file findings, scanner versions where furnished, and before and after states. The original 22-fixture Python benchmark remains separate. [Five-language evidence](../benchmarks/results/multilanguage-static.json) · [Python benchmark report](../benchmarks/results/comparison.md).

The public legacy-python-demo repository was statically imported with two indexed Python files and six safe Ruff findings. LoginProject was statically imported with five indexed JavaScript files. ESLint, Lizard and Semgrep completed on all five, and the configured rules returned zero findings there. The curated samples produced genuine positive findings. These live GitHub imports did not invoke a model or execute imported code.

## Verification boundaries

| Gate | Evidence |
|---|---|
| Source scope and security | Strict Bandit and Ruff, authenticated import preflight and retry, bounded paths and scanner options, isolated scanner environments and per-tool timeouts. |
| Candidate and export | Existing tests exercise Python signed receipts, destructive changes to artifacts, authorization and approval. Five-language contract tests use mocked provider output. The mixed-language mode cannot launch runtime verification or publish a verified ZIP. |
| Local Windows | Disposable SQLite and distinct loopback ports were used for the Windows lifecycle commands. |
| PostgreSQL and hosted workflows | Jobs remain configured. Application credentials and existing databases were preserved. A disposable PostgreSQL server and hosted runs for this commit were unavailable. |
| Live AI and sandbox | No Gemini calls or genuine container runs were made. Verified migration and regression rates remain pending. |

See the [SRS addendum](SRS_ADDENDUM.md), [traceability matrix](REQUIREMENTS_TRACEABILITY.md) and [local implementation results](../IMPLEMENTATION_STATUS.md).

Local test results: 95 backend tests passed. Eight Edge browser tests passed against the Next.js production build and disposable API. Ruff, strict Bandit, frontend lint, TypeScript, the upstream Node test, and the Next.js build passed. Windows setup and the complete launch lifecycle passed against disposable SQLite.

## Risk-aware modernization follow-up

A read-only replay of the saved LoginProject plan verified the original snapshot hash and identified two manual tasks. The historical workflow rejected the entire run at the login mode-toggle task. The proposed request-body middleware change also requires review because it touches an authentication-sensitive file. Historical analysis latency was dominated by two 504 gateway timeouts and one 503 response. The replay used the saved plan and made zero Gemini calls. No fresh provider latency or runtime result is claimed.

The follow-up passed 98 backend tests, eight Edge browser tests, Ruff, strict Bandit, frontend lint, TypeScript and the production build. The partial-candidate API integration test confirmed runtime verification, approval and export all returned HTTP 409.

Finalization Part 1 validates all contextual edits against the same candidate base. An overlapping or ambiguous edit fails before any revision is written, and the workflow provides an explanation through the existing API. Multi-language review treats token and database indicators as security-sensitive. The saved LoginProject replay remains the evidence for that repository, with zero live requests and no new latency measurement.

Finalization checks passed for 99 backend tests, seven targeted workflow tests, eight Edge browser tests, Ruff, strict Bandit, frontend lint, TypeScript and the production build.

## Finalization Part 2 static benchmark

| Language | Scanner | Previous resolved / introduced | Rerun resolved / introduced |
|---|---|---:|---:|
| Python | Ruff | 2 / 0 | 2 / 0 |
| JavaScript | ESLint | 2 / 1 | 1 / 0 |
| TypeScript and TSX | ESLint | 1 / 0 | 1 / 0 |
| Java | PMD | 1 / 0 | 1 / 0 |
| C++ | Cppcheck | 3 / 2 | 1 / 0 |

All five languages and seeded findings were detected, all five candidates parsed, and coverage was 28 completed and two partial checks. The source pairs are unchanged. JavaScript retains its unused function warning. Cppcheck retains the existing constVariable style finding and reports its checker count separately. Single-file Cppcheck has no trusted compile database or include graph. No runtime results were measured.

The JavaScript function is left in place because static evidence alone does not establish whether another script uses it. C++ const edits can affect overload resolution and callers, so the existing style finding remains visible. Automatic cleanup continues to use the existing validated Ruff fixes for Python.

Public static imports completed against disposable SQLite. LoginProject indexed five JavaScript files and ran ESLint, Semgrep and Lizard. legacy-python-demo indexed two Python files and reported six safe Ruff opportunities. The VitalScan Python file scope indexed exactly backend/app/biomarkers.py and reported five safe Ruff opportunities. sampleproject indexed five Python files. Ruff, Bandit and Radon completed for all three Python imports. The broad VitalScan import was stopped after the scoped check passed. Saved LoginProject evidence and mocked workflow tests cover risk decisions without provider calls.

Windows setup passed and the existing .env hash matched. An isolated source copy with physical Node dependencies passed start, status, authenticated workspace access, restart and clean shutdown using disposable SQLite. token.bat passed using an isolated DPAPI credential. The original development server kept its own process records and ports. A disposable PostgreSQL server and remote sandbox execution were unavailable for this phase.

Final regression results: 101 backend tests passed, including the Windows release teardown, the real ESLint rejection fixture, and signed-evidence and export guards. Ruff, strict Bandit, frontend lint, TypeScript, production build and all eight Edge browser tests passed.

Finalization Part 3 prepared an exact 3,448-byte private verification package for the saved Python candidate and verified its original, candidate, and frozen test hashes against a read-only database checkpoint. The disabled review draft has no execution authority. The public GitHub origin cannot dispatch the private saved-revision job. Actual Python 3.10 and 3.12 regression outcomes, branch coverage, held-out runtime and approved ZIP are pending. The offline Ruff replay reproduced all 22 hashes and static results with zero provider calls. See [the runtime handoff](RUNTIME_RELEASE.md).

A fresh scan of the exact saved legacy_utils.py revision recorded Ruff 8 to 5 and zero newly introduced Bandit findings. Ruff, Bandit and Radon completed on both snapshots. The earlier Ruff 8-to-0 measurement came from a separate cleanup replay. The new disabled draft failed closed before the runner was constructed.

Part 3 regression checks passed for 102 backend tests, 17 focused tests and eight Edge tests, plus Ruff, strict Bandit, frontend lint, TypeScript, the upstream policy test and the production build. The signed receipt and verified ZIP success paths in tests use simulated evidence.


## Finalization Part 4 - local release audit (2026-12-09)

### Decision

Refyn is ready for local development, static analysis and reviewable candidate workflows on the validated Windows machine. It is not production-ready. The saved Python candidate remains `VERIFICATION_PENDING`; there is no genuine target-runtime receipt, branch coverage result, held-out result, revision approval or verified ZIP for that candidate.

### Final evidence

| Check | Outcome |
|---|---|
| Backend | 102 tests passed in 380.526 seconds using the existing Python 3.13.3 virtual environment and local-loopback permissions. |
| Ruff / Bandit / dependencies | Ruff passed; strict `python -m bandit -q -r backend` passed with no unsuppressed findings; `pip check` found no broken requirements. |
| Frontend | ESLint and TypeScript passed. Next.js production build passed after the restricted-shell attempt hit a generated `.next` write permission failure. |
| Node policy test | 1 test passed. |
| Live browser | Authenticated live UI smoke passed on six workspace sections at 375px and 1280px, then disconnected to login. No screenshots or videos were captured. |
| Windows local | `setup.bat` applied Alembic migrations to isolated SQLite. The configured API, frontend, worker, PostgreSQL connection and scanner inventory reported ready. Four owned project rows were read without mutation. `start.bat` recognized the existing services and reused them. Existing services were not restarted or stopped. |
| Python benchmark | Zero-budget run matched all 22 source/candidate hashes and static metrics in the prior Part 3 replay. Runtime mode stayed pending; every row is static_only; 20.206 seconds; zero API requests and tokens. |
| Five-language scanner benchmark | All five languages detected, 28 checks completed and two Cppcheck checks partial without build context. Static evidence only. |
| Git hygiene | No active `.env`, local database, virtual environment, workspace or runtime package is tracked. A credential-pattern scan of Git history printed no values and found no examined key/token formats. Pre-existing untracked `bandit-report.json` was preserved and excluded from changes. |

The first zero-request benchmark attempt ran in the restricted shell and returned `host_compilation_failed` because compileall could not write temporary bytecode. That attempt was not counted as benchmark evidence. The rerun with required local filesystem permissions matched the preserved Part 3 candidate hashes and scanner metrics. The published benchmark results were not overwritten. No Gemini API call occurred.

The configured Supabase/PostgreSQL service was reachable for read-only readiness checks. A disposable PostgreSQL migration, queue concurrency, backup and restoration integration run was not performed. SQLite setup and migration tests passed.

### Five-language capability

| Language | Parsing and symbols | Static/security/complexity | Candidate scope | Runtime and source export |
|---|---|---|---|---|
| Python | Tree-sitter and Python AST; fixture-tested | Ruff, Bandit and Radon | Full structured plan and candidate path; safe Ruff cleanup; exact-base validated edits | Restricted Python runner protocol exists; saved candidate has no real receipt and cannot be approved/exported yet |
| JavaScript / JSX | Tree-sitter fixtures pass | ESLint, Semgrep, Lizard | Contextual static-review candidate; human review | Unsupported |
| TypeScript / TSX | Tree-sitter TS/TSX fixtures pass | ESLint/TypeScript ESLint, Semgrep, Lizard | Contextual static-review candidate; human review | Unsupported |
| Java | Tree-sitter fixture pass | PMD, Semgrep, Lizard | Contextual static-review candidate; human review | Unsupported |
| C++ | Tree-sitter fixtures pass; ambiguous `.h` excluded | Cppcheck/Semgrep and Lizard; Cppcheck partial without build context | Contextual static-review candidate; human review | Unsupported |

No multi-language runtime or verified source export is claimed. Static syntax, compilation and scanner results do not demonstrate behavior preservation.

### GitHub and external checks

Commit `64c9e8efd24eb4edb972a8328f2ca3c285144e3c` passed both hosted workflows: `Backend checks` (run `48155218405`) and `Console and database checks` (run `48155218504`). A follow-up report-only commit records these results. The saved-revision runtime workflow requires a private default-branch repository. The configured `Kabirraman/Refyn` repository is public, so it cannot run that saved candidate workflow without an operator-approved change to the repository execution boundary. No visibility change or merge was made.

Creating the requested draft PR was not possible through the connected GitHub API (HTTP 403, resource not accessible to the integration); the in-app browser could not initialize in this session. Open [the compare page](https://github.com/Kabirraman/Refyn/compare/main...feature/multilanguage-analysis?expand=1), review the diff, and create a draft PR manually. No PR or merge is claimed.

### Remaining release blockers and external limitations

- **Runtime/export:** exact saved candidate needs reviewed, genuine Python 3.10 baseline and Python 3.12 candidate execution, branch coverage, held-out tests, signed evidence, revision approval and then the verified ZIP.
- **Container/Actions:** local Docker is unavailable. Runner images, container limits and Actions container execution have not been tested for this final revision.
- **Provider:** direct and hybrid benchmark arms were quota-blocked in the saved report. This audit made zero Gemini calls.
- **Database/deployment:** no disposable PostgreSQL integration/restore exercise, production TLS/secret provisioning, host capacity check or deployment smoke was performed.

No confirmed release-blocking application defect was found by the final local tests. Production release gates that require external execution remain open. The local development readiness statement does not imply production readiness.

Exact local commands remain `setup.bat` and `start.bat`; the validated live console is `http://localhost:3000`. See the [requirements matrix](REQUIREMENTS_TRACEABILITY.md), [runtime handoff](RUNTIME_RELEASE.md), [benchmark report](BENCHMARKS.md) and [implementation status](../IMPLEMENTATION_STATUS.md).

### Verified release artifact

The project owner approved exact revision `3-b7c3830d581140538ccd282b4563d00c591be68c97b0693a534b19b19fe9162e` through the authenticated approval endpoint. Refyn generated a 1,824-byte verified ZIP with SHA-256 `70951bd1cecae0be5bdb307ec7b319f162b3aa8aaf11f540779d0e329e37d5f5`. The archive contains two Python source files plus its manifest and report. Both files matched the approved candidate byte for byte, the manifest matched the candidate and per-file SHA-256 values, and the report matched the frozen bundle and signed run. The archive entry allowlist and sensitive-content scan passed. The original snapshot, frozen tests and earlier failed signed receipt matched their prior hashes after export. The ZIP is stored locally and excluded from Git.

Private Actions run 48167014851 compiled both revisions and passed 27/27 tests on Python 3.10 and 3.12. Statement coverage was 33/33 and 32/32 respectively. Branch coverage was 2/2 in each runtime. Refyn authenticated and ingested the receipt, persisted SANDBOX_VERIFIED before approval, and retained the earlier 26/27 failed attempt. Ruff went from 8 to 1 with 7 resolved and no new findings. This evidence applies to one saved Python revision.
