# Refyn SRS v2 addendum

This addendum records the multi-language product extension to Refyn_SRS_v2.docx. The original verified Python acceptance criteria still apply.

| Area | Additional requirement | Acceptance evidence |
|---|---|---|
| Import and indexing | Accept authorized GitHub HTTPS URLs. Offer offline URL and scope preflight, show configured limits, and count indexed files and lines from the imported tree. Retry with a fresh job and preserve history. | Owner-scoped API and browser tests, real imports, and byte, file and line budget fixtures. |
| Language analysis | Extract structure in five languages. Normalize per-file scanner results and distinguish completed, not applicable, unavailable, skipped, partial, failed and timed out states. | Controlled samples and local scanner benchmark. Missing tools remain visible in analysis and Settings. |
| Candidate review | Require source-sharing consent. Validate planned references and exact patch targets. Preserve originals and tests. Report candidate hashes, syntax evidence and comparable scanner deltas. | Mocked provider contract and API integration tests. |
| Runtime and release | Only the reviewed Python workflow can acquire runtime evidence. Multilanguage review cannot approve or export a production ZIP. Signed evidence, frozen inputs and exact revision approval remain mandatory. | Denial tests and simulated signed-receipt integration tests. Genuine remote runner evidence is separate. |
| Diagnostics and local operation | Report non-secret service status and scanner inventory. Windows batch setup and lifecycle commands work without Docker Desktop. | Disposable SQLite command checks and authenticated browser checks. |
| Benchmarks | Keep Python and five-language static evidence separate. Report comparable complexity by language and tool. Collect latency and scanner status without inferring behavior from static findings. | Five manually authored source pairs and original Python benchmark artifacts. |
