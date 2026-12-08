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
