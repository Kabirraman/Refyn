# Saved-revision runtime release

This path runs the frozen original and candidate in a trusted private GitHub repository and returns a signed evidence file to the Windows worker. The app, database and signing-key copy stay on Windows. The workflow requires no Gemini credential. The Codespaces runner remains available for reviewed interactive execution.

## Connect the private Refyn repository

Install GitHub CLI on Windows and run gh auth login. Use a private repository you control and verify its default branch. For a workspace that already has Git history, retain it and inspect the configured remote. If the directory has no Git metadata, initialize it only after confirming the intended repository and branch. For an existing nonempty remote, use a clone and bring these changes into its existing history.

~~~powershell
$repo = 'YOUR_OWNER/Refyn'
gh repo view $repo --json isPrivate,defaultBranchRef
$branch = 'main' # Use your private repository's default branch.
# Only for a new local repository and an empty GitHub repository:
# git init -b $branch
git remote -v
# Only if origin is missing in an initialized checkout
git remote add origin "https://github.com/$repo.git"
git status --short
git diff --cached --name-only
git push -u origin "HEAD:$branch"
~~~

Replace main with the actual default branch. Before committing and pushing, stage and review the Refyn code and workflow changes. Keep .env, .refyn-local, .refyn-workspaces, database files, credentials, and private artifacts outside Git history. The verification workflow runs only when manually dispatched from the repository's private default branch. Only give workflow write access to people trusted to handle the signing key and verified source. The repository secrets are accessible to trusted workflows on that repository. [GitHub Actions secrets](https://docs.github.com/en/actions/reference/security/secrets).

## Prepare and review the saved revision

Use the existing job UUID. The current verified-hash package is .refyn-local/actions-job.package and its disabled review draft is .refyn-local/actions-review.draft.json. For an additional fresh read-only check, use new output filenames or run the command in a clean workspace.

~~~powershell
$job = '928b914f-a9be-48d9-be31-2ee31249ad67'
. .\scripts\environment.ps1
Import-RefynEnvironment
.\.venv\Scripts\python.exe -m scripts.runner_review $job --output .refyn-local/actions-review.draft.json --actions-package .refyn-local/actions-job.package
~~~

Use the printed paths to inspect the exact candidate, original source, existing tests and all frozen generated tests. The original inventory maps each source path to a SHA-256-named file. Copy the draft to .refyn-local/actions-review.approved.json after review. In each entry you approve, attest project_owned and manually_reviewed and enter reviewed_by. Keep all hashes unchanged. Both runtime entries must be approved. Never promote a draft automatically.

## Configure and run saved-revision verification

Generate a fresh 64-character hexadecimal key privately. Store it in the protected Windows .env and set the same value as a repository secret. The follow-up commands assume you set the PowerShell repo and job variables above.

~~~powershell
$signingKey = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
$signingKey | gh secret set REFYN_ACTIONS_EVIDENCE_KEY --repo $repo
Get-Content -LiteralPath .refyn-local/actions-job.package -Raw | gh secret set REFYN_ACTIONS_JOB_PACKAGE --repo $repo
Get-Content -LiteralPath .refyn-local/actions-review.approved.json -Raw | gh secret set REFYN_ACTIONS_REVIEW --repo $repo
gh workflow run saved-revision.yml --repo $repo -f job_id=$job
gh run list --repo $repo --workflow saved-revision.yml
~~~

The package is bounded for GitHub's secret size limit. The workflow checks the dispatch job, all hashes, exact operator review, and static security evidence before it starts Docker. It runs the original on 3.10 and evaluates the candidate on 3.12 if the baseline passes. A signed artifact is uploaded even when recorded regression gates fail. The artifact identifies the repository, commit, run, attempt, both image IDs, exact revision and frozen bundle. It carries runner-measured compilation, collection, test outcomes and coverage. An infrastructure failure before a receipt is produced leaves that execution pending. [GitHub CLI secret setup](https://cli.github.com/manual/gh_secret_set).

In the existing Windows .env, set these values once. Keep the existing application settings and credentials.

~~~dotenv
REFYN_EXECUTION_BACKEND=docker_actions
REFYN_ACTIONS_REPOSITORY=YOUR_OWNER/Refyn
REFYN_ACTIONS_EVIDENCE_DIR=.refyn-local/actions-evidence
REFYN_ACTIONS_EVIDENCE_KEY=YOUR_SAME_64_CHARACTER_HEX_KEY
~~~

Download the artifact from the specific run you started. Use its run ID, even when Actions marks the regression step failed.

~~~powershell
$run = 'GITHUB_RUN_ID'
New-Item -ItemType Directory -Force .refyn-local/actions-evidence | Out-Null
gh run download $run --repo $repo --name refyn-signed-verification --dir ".refyn-local/actions-download/$run"
Copy-Item -LiteralPath ".refyn-local/actions-download/$run/signed-evidence.json" -Destination ".refyn-local/actions-evidence/$job.json"
.\restart.bat
~~~

Use start.bat if the app is stopped. Open the existing job at [localhost](http://localhost:3000) and select **Verification → Request verification**. The authenticated owner request starts the existing worker. It authenticates the receipt, pins it to the configured repository and exact job, rechecks the saved artifacts and reruns deterministic local gates. A missing, mismatched or unsigned receipt cannot advance the pending job. Successful evidence appears with its GitHub Actions run ID. Once all gates pass, use **Report → Approve revision → Download approved ZIP**. [GitHub CLI artifact downloads](https://cli.github.com/manual/gh_run_download).

## Execute the 22 deterministic benchmark candidates and held-out tests

Review and approve each exact 3.10 baseline and 3.12 Ruff candidate together with both tests. The current draft is .refyn-local/benchmark-review.draft.json. Recreate it from benchmarks/results/raw.json with python -m benchmarks.review_draft for other results. Save approved entries in .refyn-local/benchmark-review.approved.json. Upload compact JSON to keep it within the repository secret limit. Keep the options for live Gemini and publishing disabled.

~~~powershell
$review = Get-Content -LiteralPath .refyn-local/benchmark-review.approved.json -Raw | ConvertFrom-Json
ConvertTo-Json -InputObject $review -Compress -Depth 8 | gh secret set REFYN_BENCH_REVIEW_REGISTRY --repo $repo
gh workflow run remote-containers.yml --repo $repo -f live_gemini=false -f publish_images=false
gh run list --repo $repo --workflow remote-containers.yml
gh run download BENCHMARK_RUN_ID --repo $repo --name refyn-container-evidence
~~~

Inspect the uploaded raw.json and comparison.md. Cases with missing exact review stay pending and make the completeness check fail. CI still preserves evidence from cases it could execute. Keep this artifact with its run ID before using any new artifact as the dashboard's recorded data.

## Completion report

| Requirement | Evidence and status |
|---|---|
| Freeze and bind saved inputs | Actual Supabase and workspace hashes matched for job 928b914f-a9be-48d9-be31-2ee31249ad67. Prepared a 3,448-byte package. The disabled review draft was rejected before Docker launch. |
| Static and offline evidence | Prior Ruff deterministic replay reproduced 22 hashes and static metrics. All three scanners completed on the saved candidate, with no new high-severity Bandit finding. Its host AST and compileall checks passed on Python 3.13.3. No Gemini requests were made in this phase. |
| Authenticated runtime evidence import | Implemented through the existing authenticated job action and signed file workflow. Local tests cover signature tampering, repository and revision checks, missing receipts, and export remaining gated until exact revision approval. The local successful integration path uses simulated receipts. |
| Python 3.10 and 3.12 release receipts | Pending. No accessible private Refyn repository or approved remote execution infrastructure was available to dispatch the workflow from this workspace. Bytes were kept local and no imported source was executed on Windows. |
| Held-out benchmark runtime | Pending for all 22 deterministic candidates. Ruff static results remain available. |
| Windows startup and verified export | The same launcher and review flow are used. Production ZIP export remains blocked for the real job until both genuine runtime receipts and all deterministic gates pass, followed by approval. |
| Local regression | All 86 backend tests passed in 196.706 seconds. All 8 Edge tests passed. Ruff, pip check, frontend lint, TypeScript, the origin policy test, the production build and workflow YAML parsing passed. |
