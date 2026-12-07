# Refyn benchmark comparison

Started 2026-12-07T17:26:00.111367+00:00 with gemini-3.5-flash. Runtime mode is pending.

| Approach | Static scans | Resolved findings | Net reduction | New security (high) | Complexity Δ | Maintainability Δ |
|---|---:|---:|---:|---:|---:|---:|
| Ruff-only | 22/22 | 13 | 13 | 0 (0) | 0 | 0.000 |
| Direct LLM | 0/22 | Pending | Pending | Pending (Pending) | Pending | Pending |
| Refyn hybrid | 0/22 | Pending | Pending | Pending (Pending) | Pending | Pending |

| Approach | Sandbox verified | Regression tests passed | Held-out failures | Sandbox repair success | Repair attempts | Total seconds | Metered tokens | Unmetered requests | Fresh requests | Cached responses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ruff-only | Pending | Pending | Pending | Pending | 0 | 15.108 | 0 | Pending | 0 | 0 |
| Direct LLM | Pending | Pending | Pending | Pending | 0 | 0.697 | Pending | 1 | 1 | 0 |
| Refyn hybrid | Pending | Pending | Pending | Pending | 0 | Pending | Pending | 0 | 0 | 0 |

Sandbox rates use only fixtures with completed sandbox evaluations. Local reviewed executions, when present, contribute regression counts and appear separately in the raw report. Missing evidence stays null. Static totals cover measured fixtures and cannot establish cross-arm uplift on incomplete or different cohorts. Repair attempts preserve initial failures.

## Fixture outcomes

| Fixture | Approach | Outcome | Evidence source | Reason |
|---|---|---|---|---|
| alias-error | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| alias-error | Direct LLM | quota_blocked | fresh | provider_quota_exhausted |
| alias-error | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| branch | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| branch | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| branch | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| dict-type | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| dict-type | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| dict-type | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| digest | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| digest | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| digest | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| division | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| division | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| division | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| exception | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| exception | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| exception | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| format | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| format | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| format | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| format-protocol | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| format-protocol | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| format-protocol | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| io-open | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| io-open | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| io-open | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| list-type | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| list-type | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| list-type | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| lru-cache | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| lru-cache | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| lru-cache | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| manual-close | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| manual-close | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| manual-close | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| object-base | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| object-base | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| object-base | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| optional | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| optional | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| optional | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| percent | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| percent | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| percent | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| set-type | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| set-type | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| set-type | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| super | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| super | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| super | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| tuple-type | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| tuple-type | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| tuple-type | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| unicode | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| unicode | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| unicode | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| union | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| union | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| union | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| utc-naive | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| utc-naive | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| utc-naive | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
| yield-loop | Ruff-only | static_only | deterministic | reviewed_runtime_unavailable |
| yield-loop | Direct LLM | quota_blocked | — | provider_quota_exhausted |
| yield-loop | Refyn hybrid | quota_blocked | — | provider_quota_exhausted |
