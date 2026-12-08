# Saved-revision runtime release

This path runs the frozen original and candidate in a trusted private GitHub repository and returns a signed evidence file to the Windows worker. The app, database and signing-key copy stay on Windows. The workflow requires no Gemini credential. The Codespaces runner remains available for reviewed interactive execution.

## Connect the private Refyn repository

The configured origin, Kabirraman/Refyn, is public. The existing saved-revision workflow requires a trusted private default branch. Select a private Refyn repository you control and explicitly authorize the reviewed code and package transfer there. Keep the public origin and its default branch separate from this runtime handoff.

~~~powershell
gh auth login
$repo = 'YOUR_OWNER/YOUR_PRIVATE_REFYN'
$branch = 'feature/multilanguage-analysis'
gh repo view $repo --json isPrivate,defaultBranchRef
git status --short
git log -1 --oneline
# Run only after confirming a private destination and authorizing the branch push.
git push "https://github.com/$repo.git" "HEAD:refs/heads/$branch"
~~~

Use the tested branch as the private repository's default branch if that repository is dedicated to verification. For an established private repository, have its maintainers review and incorporate the tested revision into the default branch through their normal process. Leave credentials, runtime artifacts, local databases and workspaces outside Git. Give workflow write access only to people trusted with the signing key and source. [GitHub Actions secrets](https://docs.github.com/en/actions/reference/security/secrets).

## Prepare and review the saved revision

Use the existing job UUID. The fresh hash-checked package is .refyn-local/part3-actions-job.package and its disabled review draft is .refyn-local/part3-actions-review.draft.json. The package matches the earlier 3,448-byte package byte for byte. Its SHA-256 is 42aa6bef85320bb549c0a6f3b7aebfff0efffe6bae5ad6a39815bd6c0567c07c. For an additional fresh read-only check, use new output filenames or run the command in a clean workspace.

~~~powershell
$job = '928b914f-a9be-48d9-be31-2ee31249ad67'
. .\scripts\environment.ps1
Import-RefynEnvironment
.\.venv\Scripts\python.exe -m scripts.runner_review $job --output .refyn-local/actions-review.recheck.json --actions-package .refyn-local/actions-job.recheck.package
~~~

Use the printed paths to inspect the exact candidate, original source, existing tests and all frozen generated tests. The original inventory maps each source path to a SHA-256-named file. Copy .refyn-local/part3-actions-review.draft.json to .refyn-local/actions-review.approved.json after review. In each entry you approve, attest project_owned and manually_reviewed and enter reviewed_by. Keep all hashes unchanged. Both runtime entries must be approved. Never promote a draft automatically. Package preparation rejects snapshots containing recognized private paths such as .env, token stores, private keys and local databases. Keep rejected files out of the reviewed repository snapshot; editing an existing package would invalidate its identity.

## Configure and run saved-revision verification

Generate a fresh 64-character hexadecimal key privately. Store it in the protected Windows .env and set the same value as a repository secret. The follow-up commands assume you set the PowerShell repo and job variables above.

~~~powershell
if ((gh repo view $repo --json isPrivate --jq '.isPrivate') -ne 'true') {
    throw 'Saved-revision transfer requires a private repository.'
}
$signingKey = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
$signingKey | gh secret set REFYN_ACTIONS_EVIDENCE_KEY --repo $repo
Get-Content -LiteralPath .refyn-local/part3-actions-job.package -Raw | gh secret set REFYN_ACTIONS_JOB_PACKAGE --repo $repo
Get-Content -LiteralPath .refyn-local/actions-review.approved.json -Raw | gh secret set REFYN_ACTIONS_REVIEW --repo $repo
$runtimeRef = gh repo view $repo --json defaultBranchRef --jq '.defaultBranchRef.name'
gh workflow run saved-revision.yml --repo $repo --ref $runtimeRef -f job_id=$job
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

Review and approve each exact 3.10 baseline and 3.12 Ruff candidate together with both tests. The fresh draft is .refyn-local/part3-benchmark-review.draft.json. It contains 88 disabled entries for the exact baseline and candidate test invocations. Recreate it from benchmarks/results/raw.json with python -m benchmarks.review_draft for other results. Save approved entries in .refyn-local/benchmark-review.approved.json. Upload compact JSON to keep it within the repository secret limit. Keep the options for live Gemini and publishing disabled.

~~~powershell
$review = Get-Content -LiteralPath .refyn-local/benchmark-review.approved.json -Raw | ConvertFrom-Json
ConvertTo-Json -InputObject $review -Compress -Depth 8 | gh secret set REFYN_BENCH_REVIEW_REGISTRY --repo $repo
gh workflow run remote-containers.yml --repo $repo --ref $runtimeRef -f live_gemini=false -f publish_images=false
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

### Finalization Part 3 checkpoint

The read-only recheck matched the saved original, candidate and four frozen test files. The package is byte-identical to the prior 3,448-byte package. Python 3.10 and 3.12 compilation, collection, regressions and branch coverage are pending. No genuine receipt was available to import and the saved run remains VERIFICATION_PENDING. The verified ZIP gate remains closed. The public origin requires a private destination and the exact artifacts require operator approval before dispatch.

Ruff, Bandit and Radon completed before and after on the one modified production file. The exact revision measured Ruff 8 to 5 and zero new Bandit findings. The earlier 8-to-0 cleanup replay was separate. The disabled review draft stopped the real package preflight before runner construction.

### First approved saved-revision execution

[Private Actions run 48164528269](https://github.com/Kabirraman/Refyn-verification/actions/runs/48164528269) produced a genuine signed receipt. Both container compilation checks passed. Python 3.10 passed 27 of 27 tests in 0.143 seconds. Python 3.12 passed 26 of 27 in 0.266 seconds. Both measured 100% statement and branch coverage. The candidate failed the frozen mock assertion in test_read_file_basic after its open call omitted the explicit read mode. The authenticated application recorded regression_failed for revision 1. The operator must review any repaired revision before another dispatch. Verified export remains blocked.

### Explicit read mode repair

Ruff UP015 reproduced the removal of the explicit read mode when fixing a standalone source snippet. The deterministic bounded repair of the previously cleaned candidate restores the original call and leaves it in place through candidate publication. Static review reported 8 to 1 Ruff findings, with UP015 remaining. Revision 3 and its freshly prepared package are pending operator approval. The original snapshot and frozen tests match the approved package byte for byte. The earlier regression result and signed receipt remain on record.

### Revision 3 runtime result

Private Actions run 48167014851 passed. Both compilation checks passed and both runtimes passed 27/27 tests. Baseline statement coverage was 33/33 and candidate statement coverage was 32/32. Branch coverage was 2/2 on each runtime. Runner durations were 0.232 seconds and 0.296 seconds respectively. Ruff findings went from 8 to 1, with 7 resolved and 0 introduced. The retained finding is UP015.

The signed receipt SHA-256 is 6989087fc004b8aca5a49a41045bbf9e983f2cba255735015a0d440218577cfd. Refyn authenticated it and persisted SANDBOX_VERIFIED, with successful original, candidate and frozen test bundle integrity checks. The previous failed revision remains in the persisted attempt history and its receipt is retained separately. A verified ZIP request returned HTTP 409 before revision approval. Exact revision approval and the actual ZIP check remain pending.

### Verified release artifact

The project owner approved exact revision `3-b7c3830d581140538ccd282b4563d00c591be68c97b0693a534b19b19fe9162e` through the authenticated approval endpoint. Refyn generated a 1,824-byte verified ZIP with SHA-256 `70951bd1cecae0be5bdb307ec7b319f162b3aa8aaf11f540779d0e329e37d5f5`. The archive contains two Python source files plus its manifest and report. Both files matched the approved candidate byte for byte, the manifest matched the candidate and per-file SHA-256 values, and the report matched the frozen bundle and signed run. The archive entry allowlist and sensitive-content scan passed. The original snapshot, frozen tests and earlier failed signed receipt matched their prior hashes after export. The ZIP is stored locally and excluded from Git.

Private Actions run 48167014851 compiled both revisions and passed 27/27 tests on Python 3.10 and 3.12. Statement coverage was 33/33 and 32/32 respectively. Branch coverage was 2/2 in each runtime. Refyn authenticated and ingested the receipt, persisted SANDBOX_VERIFIED before approval, and retained the earlier 26/27 failed attempt. Ruff went from 8 to 1 with 7 resolved and no new findings. This evidence applies to one saved Python revision.
