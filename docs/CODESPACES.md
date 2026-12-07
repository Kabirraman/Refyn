# Refyn in GitHub Codespaces

Open a Codespace from the repository using the checked-in devcontainer. The Docker-in-Docker feature starts a dedicated development daemon. The setup command installs Python and frontend dependencies. Port 3000 is forwarded automatically. Confirm Private in the Codespaces Ports tab. Forward port 8000 manually and privately only for API debugging. Keep PostgreSQL and the daemon socket unforwarded. [GitHub Codespaces port forwarding](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace).

## Compose startup

From the Codespaces repository terminal, set the named variables in the shell or a private, untracked Compose environment file. Use a URL-safe random database password or percent-encode the password within the URL.

| Variable | Value |
|---|---|
| POSTGRES_PASSWORD | A random password for this disposable development database |
| REFYN_COMPOSE_DATABASE_URL | postgresql+psycopg://refyn:PASSWORD@db:5432/refyn |
| REFYN_TOKEN_OWNERS | JSON object mapping a SHA-256 digest of a random bearer token to an operator ID |
| REFYN_APPROVED_REPOS | Comma-separated approved GitHub owner/repository names |
| GEMINI_API_KEY | Optional Codespaces secret required for live modernization |
| GEMINI_MODEL | Optional model override, default gemini-3.5-flash-lite |

Generate the login token using a password manager or Python secrets.token_urlsafe(32), store it privately, and put only its digest in REFYN_TOKEN_OWNERS. Avoid shell tracing and logs when loading secrets.

~~~bash
docker compose up -d --build
curl --fail http://127.0.0.1:3000/api/v1/health/ready
~~~

Open the private port-3000 forwarding link and enter the operator token. Compose runs migrations before the API and worker start. The frontend shares the API service's network namespace for the existing loopback HTTP upstream policy. The Compose worker supports import, analysis, planning and candidate generation. Its execution mode remains pending. Stop the stack with docker compose down.

## Opt-in runner in a dedicated Codespace

Use a dedicated Codespace for reviewed execution. Build immutable local runner image IDs. Start only the database via Compose so the API and dedicated worker can use loopback PostgreSQL and the worker can reach the Codespace daemon without mounting its socket into the application containers.

~~~bash
docker compose -f compose.yaml -f .devcontainer/postgres-loopback.yaml up -d --wait db
export DATABASE_URL='postgresql+psycopg://refyn:PASSWORD@127.0.0.1:5432/refyn'
.venv/bin/python -m alembic upgrade head

for runtime in 3.10 3.12; do
  docker build -f runner/Dockerfile --build-arg PYTHON_VERSION="$runtime" -t "refyn-fixture:$runtime" .
done

export BASELINE_IMAGE="$(docker image inspect -f '{{.Id}}' refyn-fixture:3.10)"
export TARGET_IMAGE="$(docker image inspect -f '{{.Id}}' refyn-fixture:3.12)"
.venv/bin/python -m tests.container_smoke
~~~

The smoke test uses the checked-in list annotation fixture, its fixed regression and held-out contracts, and a deliberately incorrect transformation expected to fail. It writes container-receipts.json from actual runs.

For application verification, inspect and explicitly approve the exact project-owned original, candidate and every test file. Keep the review registry in an operator-controlled file outside WORKSPACE_ROOT. Its JSON array contains ReviewedFixture records with project_id, owner, repository_url, original_hash, revision_hash, bundle_hash, runtime, reviewed_by, project_owned and manually_reviewed. Supply a record for each approved revision, runtime and bundle. Unreviewed generated tests and candidates stay pending.

~~~bash
export REFYN_EXECUTION_BACKEND=docker
export REFYN_REVIEWED_FIXTURES=/absolute/operator-controlled/reviewed.json
export REFYN_DOCKER_CONFIG="$(.venv/bin/python -c 'import json,os; print(json.dumps(dict(endpoint="local",baseline_image=os.environ["BASELINE_IMAGE"],target_image=os.environ["TARGET_IMAGE"],timeout_seconds=120)))')"
.venv/bin/python -m backend.refyn.worker
~~~

Run the API and frontend in separate terminals using the same database, workspace and authentication configuration.

~~~bash
.venv/bin/python -m uvicorn backend.refyn.api:create_app --factory --host 127.0.0.1 --port 8000
npm --prefix frontend run dev -- --hostname 0.0.0.0
~~~

The Docker daemon is an operator capability. Restrict access to the dedicated worker and store no unrelated secrets in its Codespace. Execution containers use fixed commands, no network, no daemon socket, a read-only root, read-only inputs, non-root UID, capability restrictions and bounded scratch, memory, CPU, process count and time. This runner is for reviewed fixtures.

## Connect a Windows app to the Codespaces runner

Use a dedicated Codespace on your Refyn repository. The Windows API, worker, database connection and frontend continue to run through `start.bat`. The Codespace requires the runner images and reviewed fixture registry. Keep it free of application database, login and Gemini credentials. Check the personal Codespaces quota and stop the Codespace after testing. [Included Codespaces usage](https://docs.github.com/en/codespaces/troubleshooting/troubleshooting-included-usage).

1. From PowerShell at the Refyn root, check the saved job and write a review draft. Use the UUID shown in the job page. This command reads the configured database and local snapshots without changing the job or its artifacts.

   ~~~powershell
   . .\scripts\environment.ps1
   Import-RefynEnvironment
   .\.venv\Scripts\python.exe -m scripts.runner_review YOUR_JOB_UUID --output .refyn-local/runner-review.draft.json
   ~~~

2. Check ownership and manually inspect the exact original tree, candidate tree, and all existing and generated tests at the paths printed by the command. The original snapshot's `inventory.json` maps each source path to its SHA-256-named file. If approved, copy the draft to `.refyn-local/runner-review.approved.json`. Set `project_owned` and `manually_reviewed` to `true` and `reviewed_by` to your operator ID in each approved entry. Keep the hashes unchanged. An unchanged draft fails the runner's approval check. Keep both files private and outside the workspace artifact directory.

3. Generate a shared key locally with `.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"`. Store it privately and add it to the selected repository's Codespaces secrets as `REFYN_REMOTE_RUNNER_KEY`. Restart the Codespace if necessary to load it. Install GitHub CLI on Windows and sign in with `gh auth login --scopes codespace`. For an existing login missing that scope, run `gh auth refresh -h github.com -s codespace`. Use `gh codespace list` to get the Codespace name. In the Codespace terminal run `mkdir -p "$HOME/.refyn-review" && chmod 700 "$HOME/.refyn-review"`. From Windows, upload only the approved registry over GitHub CLI. [GitHub CLI copy command](https://cli.github.com/manual/gh_codespace_cp).

   ~~~powershell
   gh codespace cp -c YOUR_CODESPACE .refyn-local/runner-review.approved.json remote:.refyn-review/reviewed.json
   ~~~

4. Build the runner images and start the runner in the Codespace terminal. Keep this port private and bind to loopback. Use a single server process so requests share the replay guard and the execution limit.

   ~~~bash
   for runtime in 3.10 3.12; do
     docker build -f runner/Dockerfile --build-arg PYTHON_VERSION="$runtime" -t "refyn-fixture:$runtime" .
   done
   export BASELINE_IMAGE="$(docker image inspect -f '{{.Id}}' refyn-fixture:3.10)"
   export TARGET_IMAGE="$(docker image inspect -f '{{.Id}}' refyn-fixture:3.12)"
   export REFYN_REVIEWED_FIXTURES="$HOME/.refyn-review/reviewed.json"
   export REFYN_DOCKER_CONFIG="$(.venv/bin/python -c 'import json,os; print(json.dumps(dict(endpoint="local",baseline_image=os.environ["BASELINE_IMAGE"],target_image=os.environ["TARGET_IMAGE"],timeout_seconds=120)))')"
   .venv/bin/python -m uvicorn backend.refyn.remote_runner:create_runner_app --factory --host 127.0.0.1 --port 8787 --workers 1 --no-access-log
   ~~~

5. Leave this tunnel running in a separate Windows terminal. Use the local endpoint through GitHub CLI, and keep the Codespaces port private. [GitHub CLI port forwarding](https://docs.github.com/en/codespaces/developing-in-a-codespace/using-github-codespaces-with-github-cli).

   ~~~powershell
   gh codespace ports forward 8787:8787 -c YOUR_CODESPACE
   ~~~

6. Add these lines to the existing Windows `.env` and restart Refyn using `restart.bat`. For a stopped app, use `start.bat`.

   ~~~dotenv
   REFYN_EXECUTION_BACKEND=docker_remote
   REFYN_REMOTE_RUNNER_URL=http://127.0.0.1:8787
   REFYN_REMOTE_RUNNER_KEY=YOUR_SAME_64_HEX_CHARACTER_KEY
   ~~~

7. At [localhost:3000](http://localhost:3000), open the saved job and select **Verification → Request verification**. Refyn checks the stored hashes, runs the original on Python 3.10 and the candidate on Python 3.12, and retains the evidence for that exact revision. A blocked runner leaves the job eligible for another verification request. A failed baseline stops verification. A candidate regression leaves the saved revision available for inspection. **Request bounded repair** explicitly authorizes Gemini for another attempt. Each new revision requires a new runner registry entry, up to three total transformation attempts. After both genuine runtime receipts and the deterministic gates pass, use **Report → Approve revision → Download approved ZIP**.

## Run on GitHub Actions

Push the files to the authorized GitHub repository. On its default branch, open Actions, select **Remote container verification**, and choose **Run workflow**. The workflow also runs on pushes to main when main is the default branch. It uses disposable PostgreSQL credentials, exercises distinct concurrent job claims, builds runner and app images, checks trusted positive and negative regression receipts through the signed runner transport, benchmarks the reviewed corpus with Ruff, and probes Compose through the frontend. Download the refyn-container-evidence artifact from the run. It contains receipts and benchmark evidence when those steps produce them. Provider-backed benchmark arms remain pending in CI. Optionally select publish_images when dispatching from the default branch. Only after the verification job passes, Actions publishes commit-tagged backend, frontend and runner images to GHCR with the repository-scoped workflow token. Use the resulting image digests in runner configuration. Deployment to an external environment requires a separate authorized target.

These remote steps are configured. This workspace has no usable Git remote or accessible installed Refyn repository for dispatch, so the run and resulting isolation, PostgreSQL and benchmark evidence are pending. Windows local development remains available through scripts/dev.ps1 without Docker.

The verification job also dumps its disposable PostgreSQL database, restores it into a separate database, and checks the restored migration revision and sentinel record. Select live_gemini on a default-branch dispatch to run the opt-in provider smoke check. Configure GEMINI_API_KEY as a repository Actions secret. The test uses a fixed curated module and uploads only measurements and status evidence. On a configured Codespace, the same check runs with .venv/bin/python -m tests.live_gemini.
