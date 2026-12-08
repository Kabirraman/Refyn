# Benchmark protocol

Refyn compares Ruff-only safe modernization fixes, one direct structured Gemini transformation, and the production Refyn LangGraph workflow with Tree-sitter, scanners, deterministic cleanup and bounded repair. The 22 fixture directories each contain a legacy module, a regression contract and an independent held-out contract. Only curated module source and agent-generated evidence go to Gemini. Neither benchmark test suite enters a provider request. Only visible regression or security failures can select hybrid repair. Held-out failures still disqualify a migration. The first candidate and every repair outcome are retained in the raw result.

## Run and replay

From the repository root in Windows PowerShell:

~~~powershell
. .\scripts\environment.ps1
Import-RefynEnvironment
.\.venv\Scripts\python.exe -m benchmarks.run --max-requests 0
~~~

The default spends zero new requests and can replay valid local cache entries. Supply a positive --max-requests budget for live calls across both provider arms. A fresh run stops sending requests after quota, capacity or authentication failures. Other errors are recorded per fixture. Use --refresh to bypass cache reads and --output PATH to preserve previous comparisons. Save failure artifacts alongside later runs when comparing versions.

The cache defaults to .refyn-local/benchmark-cache. A key covers model, SDK version, prompts, request input, generation parameters and response schema. The harness revalidates the cached structured result before use. Failed requests are never cached. JSON separates fresh requests, cache hits, metered and unmetered requests, and previously measured cached tokens. Cached responses do not consume any new provider tokens. Elapsed time for a cached replay describes that replay.

## Run identical runtime gates

A sandbox run evaluates the same original and contracts on Python 3.10 and every reviewed candidate on 3.12. Both suites must compile, collect the same nonzero set of tests as the baseline, and finish with all tests passing and no skips. The candidate must change the source, complete scanners, introduce no high-severity Bandit finding, and provide regression coverage. Each runtime sees only the module and the selected test suite.

Generate a non-authorizing registry from the benchmark artifact and the checked-in contracts:

~~~powershell
.\.venv\Scripts\python.exe -m benchmarks.review_draft benchmarks/results/raw.json .refyn-local/benchmark-review.draft.json
~~~

The operator reviews the exact module, each approved candidate and both test files. For each approved registry entry, attest ownership and manual review and fill reviewed_by. Keep the hashes unchanged and store the approved registry outside the data workspace. If a hybrid repair proposes a new revision, repeat exact review for that revision. Valid cached stage outputs make it possible to replay without spending provider quota.

For the Windows app and benchmarks, configure the private tunnel described in [Codespaces setup](CODESPACES.md#connect-a-windows-app-to-the-codespaces-runner) and load the approved benchmark registry on the remote service. Set REFYN_BENCH_RUNTIME=docker_remote on Windows with REFYN_REMOTE_RUNNER_URL and REFYN_REMOTE_RUNNER_KEY configured for that tunnel. For the dedicated Linux Docker benchmark probe, build benchmarks/Dockerfile for Python 3.10 and 3.12 from the benchmarks directory. Set REFYN_BENCH_RUNTIME=docker, REFYN_BENCH_IMAGE_310, REFYN_BENCH_IMAGE_312, and REFYN_REVIEWED_FIXTURES. The harness resolves local image IDs and verifies the reported runtime. The dedicated GitHub Actions smoke test uses the checked-in reviewed fixture. Corpus execution on Actions requires the separately approved REFYN_BENCH_REVIEW_REGISTRY repository secret. The existing workflow publishes benchmark artifacts and defaults to static-only corpus evaluation when the registry is absent.

The optional trusted_local mode uses the same operator registry and the existing trusted development runner. Those results contribute local test metrics and never set sandbox verification. When runtime or exact review is unavailable, missing outcomes stay pending.

## Read the evidence

The run writes raw.json and comparison.md to benchmarks/results unless overridden with --output. The Benchmarks page reads the recorded JSON and charts measured values, with case-level outcomes and a raw JSON download. JSON includes source and test hashes, candidate text, scanner and runtime details, per-stage timing and request provenance. Static counts use Ruff modernization rules and Bandit, complexity uses Radon block-score sums, and maintainability uses Radon's index. Resolved findings and net reduction are separate metrics. The sandbox success denominator includes only complete sandbox evaluations. The repair success denominator includes fixtures with a sandbox-evaluated repair. Missing measurements are null, and totals from different incomplete subsets do not establish an uplift between approaches.

## Finalization Part 3 offline replay

The deterministic replay reproduced all 22 candidate hashes, frozen test hashes and static metrics from the published results. It resolved 13 findings and introduced zero security findings, with zero complexity and maintainability delta. It recorded 19.980 seconds across the Ruff arm and zero API calls or tokens. Direct and hybrid rows are unexecuted in this replay, and the original report preserves the earlier quota-blocked attempt. Baseline and candidate runtime counts, branch coverage, verified rates and repair outcomes remain pending. The separate five-language static benchmark remains available.

~~~powershell
$env:REFYN_BENCH_RUNTIME = 'pending'
.\.venv\Scripts\python.exe -m benchmarks.run --max-requests 0 --output .refyn-local/part3-final-ruff
~~~

For a later live comparison after model availability, quota and source-sharing approval are confirmed, use the same command with a positive bounded --max-requests value and a new output directory. The harness reads applicable validated caches and stops when the budget or provider quota is exhausted. Run held-out verification using the existing [private Actions handoff](RUNTIME_RELEASE.md#execute-the-22-deterministic-benchmark-candidates-and-held-out-tests).

## Finalization Part 4 replay

The final zero-request rerun used the existing virtual environment with ordinary local filesystem permissions, `REFYN_BENCH_RUNTIME=pending`, and `--max-requests 0`. All 22 Ruff rows completed as `static_only`; each source hash, candidate hash, baseline and candidate scan, issue delta, security delta, complexity and maintainability result matched the prior `.refyn-local/part3-final-ruff/raw.json` row exactly. The rerun took 20.206 seconds and made zero provider requests using zero tokens. It did not execute regression or held-out tests, so runtime verification, coverage, and verified migration rates remain pending. The direct LLM and hybrid rows remain unexecuted by design in this zero-budget replay.

The first replay attempt from the restricted shell returned `host_compilation_failed` for all fixtures because temporary bytecode writes were denied. It was retained as a failed environment attempt and was not treated as benchmark evidence. The permitted rerun reproduced the saved hashes and metrics. The published benchmark files were not overwritten.

The five-language static benchmark was also rerun from the local toolchain: all five fixture languages were detected, with 28 completed scanner checks and two partial checks. Its generated report remains in the ignored `.refyn-local` directory; the checked-in five-language artifact and historical results were preserved. This is scanner evidence only, not behavioral or runtime evidence.
