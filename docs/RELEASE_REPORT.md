# Refyn release decision — 6 December 2026

**Withhold the restricted-access MVP release.** The runnable slice is an authenticated, read-only project console. No production workflow imports a repository and produces an approved artifact. All 31 functional requirements, 10 non-functional requirements and seven gates from SRS v2 have entries in [the traceability matrix](REQUIREMENTS_TRACEABILITY.md). A mapped entry alone carries no acceptance credit.

## Implemented and exercised

FR-01 covers authentication and owner checks on current routes. FR-19 has polling, stored stage/status/attempts and responsive console states. FR-24 has public liveness and schema-aware readiness for both console tables. FR-02–04 have tested URL, path, Git mode and snapshot digest primitives. FR-21 denies export even when a status says approved but revision evidence is missing. FR-22 and NFR-05 have SQLite project/job metadata durability evidence. NFR-06–08 have partial evidence for typed APIs, build tooling, keyboard interaction and request IDs. No implemented agent, approved export, parser service or production worker was found.

## Checks executed on Windows

| Check | Evidence and scope |
|---|---|
| Python 3.13 backend and release suite | 16 tests passed in 21.96 s with deprecation warnings promoted to errors. Includes authentication, ownership, safe errors, paths, Git modes, snapshot collisions, benchmark evidence, denied export and local recovery. |
| Static checks | Ruff passed for backend, tests and benchmark harness/probe. Bandit scanned backend including migration code and returned success with no reported findings. pip check found no broken requirements. These checks do not certify dependency or deployment security. |
| Frontend | ESLint, strict TypeScript and the Next.js 16.5.0 webpack production build passed. One Node upstream-policy test passed across six configurations. |
| Browser end to end | Two Edge tests passed in 5.8 s at 375 and 1280 px against the production frontend, its real proxy and FastAPI with isolated fixture records. Covered keyboard login, recorded run states, disconnect, errors and overflow. Both proxied health endpoints responded successfully. |
| Migration and readiness | Applied Alembic revision 0001_console twice to a temporary SQLite database. Fresh unmigrated DB returned 503 readiness. Regression test confirmed a missing jobs table returns 503 while liveness returns 200. |
| Restart and restore | Started a real Uvicorn process, checked an owned project and failed job, took a SQLite online backup, restarted the service, then restored to a separate DB and started another process. Metadata survived and export remained denied. No artifact store, approval history or worker lease recovery was exercised. |
| CI/CD | Parsed both workflow YAML files. Added frontend, browser, lint, security, benchmark-image build and PostgreSQL migration jobs. Hosted Actions, registry publication, operator deployment and rollback were not executed. Local directory lacks a usable Git checkout, so this report is not associated with a verified commit SHA. |
| Docker and PostgreSQL | Docker CLI, psql, pg_dump and pg_restore unavailable on PATH. Benchmark Docker image builds, container restrictions, Postgres migration and backup/restore were not executed locally. Application images, Compose deployment and TLS proxy configuration are missing. |
| Migration workflow E2E / benchmark | Cannot run import → baseline → transform → verify → approve → export or a worker-driven failure/cancel path. Existing benchmark evidence covers 20 Ruff static runs and 12 of 20 findings resolved. Direct Gemini, hybrid, behavioral verification and repair success remain unmeasured. |

## Commands for the implemented console

From the repository root, create and activate a virtual environment. The release target is Python 3.12. This local audit used 3.13. Supply environment variables to the process using a secret store or shell. The application does not load .env.example. Configure DATABASE_URL, REFYN_TOKEN_OWNERS and the frontend build-time REFYN_API_ORIGIN as described in [API configuration](API.md). Use a new empty database for initial migration. Reconcile existing unversioned schemas before upgrading. The migration creates only projects and jobs.

~~~sh
python -m pip install -r backend/requirements.txt
python -m alembic upgrade head
python -m uvicorn backend.refyn.api:create_app --factory --host 127.0.0.1 --port 8000
~~~

In a second terminal:

~~~sh
cd frontend
npm ci
npm run lint
npm run typecheck
npm run build
npm start -- --hostname 127.0.0.1
~~~

Check GET /api/v1/health/live and /api/v1/health/ready, then authenticate and read /api/v1/projects. The console requires existing owned records. For repeatable local browser tests, use python -m tests.browser_fixture **in place of** the normal API process, then run npx playwright test from frontend with a locally installed Playwright browser or BROWSER_CHANNEL=msedge. The test server binds to loopback and uses disposable fixture credentials. The reproducible migration/restart/restore drill runs with python -m unittest discover -s tests -p test_release.py -v.

For a future Postgres deployment, apply the same Alembic command with a postgresql+psycopg URL. Take a consistent metadata backup with pg_dump -Fc and restore using pg_restore --exit-on-error into an empty isolated database. Supply connection parameters through protected configuration. Back up approved artifacts and their manifest at the same consistent revision, restore both, and verify hashes and authorization before cutover. No artifact backup implementation, scheduled backup, measured 24-hour RPO or four-hour RTO exists. Rollback of this initial migration drops both tables. Use a tested backup and an isolated restore target before any destructive operation.

## Security and release gates

Bearer tokens remain valid until operator rotation. Ingress limits, quotas, production TLS, runner isolation, model secret handling, immutable tests and revision-specific approval all require deployment or implementation evidence. No public repository execution should be enabled. See [security review](SECURITY.md) and [benchmark evidence](../benchmarks/results/comparison.md).

| Gate | Decision | Missing acceptance evidence |
|---|---|---|
| G1 Mandatory flows | Blocked | Repository ingestion, five-language parsing, planning, baseline, migration, repair and verified export. |
| G2 Failed/cancelled export | Partial, open | HTTP denial tested on stored states. Worker-driven failure/cancellation followed by export denial remains untested. |
| G3 Immutability | Blocked | Digest helpers pass. No frozen bundle and original integrity checks through a migration. |
| G4 Isolation and access | Partial, open | Owner checks pass. No restricted runner or live container security exercise. |
| G5 CI and security | Partial, open | Local checks pass. Hosted CI and deployment security review remain outstanding. |
| G6 Deploy and recover | Partial, open | SQLite console migration/restart/restore passed. Production topology, PostgreSQL, approved artifacts, backup scheduling, rollback and worker recovery unverified. |
| G7 Benchmarks | Partial, open | Published static Ruff evidence. Missing independent runtime evaluation and direct/hybrid comparison. |

No deployment, image publication or external push was performed.
