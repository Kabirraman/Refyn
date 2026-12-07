"""Aggregate the same measured evidence for the API and offline report."""

from collections import Counter
from statistics import mean

NAMES = {
    "ruff": "Ruff-only",
    "direct_llm": "Direct LLM",
    "refyn_hybrid": "Refyn hybrid",
}


def total(rows, key):
    values = [r[key] for r in rows if r.get(key) is not None]
    return sum(values) if values else None


def summarize(data):
    arms = {}
    for arm in NAMES:
        rows = [r for r in data["rows"] if r["arm"] == arm]
        scored = [
            next(
                (
                    a
                    for a in reversed(r.get("repair_attempts", []))
                    if a.get("verified") is True
                ),
                r,
            )
            for r in rows
        ]
        scans = [r for r in scored if "candidate_scan" in r]
        tested = [
            r
            for r in scored
            if all(s in r.get("runs", {}) for s in ("regression", "heldout"))
        ]
        verified = [r["verified"] for r in tested if r.get("verified") is not None]
        repairs = [
            r["repair_success"] for r in rows if r.get("repair_success") is not None
        ]
        reg = [
            r["runs"]["regression"] for r in scored if "regression" in r.get("runs", {})
        ]
        durations = [r["latency_s"] for r in rows if r.get("latency_s") is not None]
        arms[arm] = dict(
            fixtures=len(rows),
            candidate_scans=len(scans),
            runtime_evaluated=len(tested),
            sandbox_evaluated=len(verified),
            verified=sum(verified) if verified else None,
            regression_passed=total(reg, "passed"),
            regression_collected=total(reg, "collected"),
            heldout_failures=total(tested, "heldout_failures"),
            local_passed=total(tested, "local_development_passed"),
            coverage_delta=total(tested, "coverage_change_pp"),
            issues=total(scans, "issues"),
            resolved=total(scans, "resolved"),
            net_reduction=total(scans, "net_reduction"),
            new_security=total(scans, "new_security"),
            new_high=total(scans, "new_high"),
            complexity_delta=total(scans, "complexity_delta"),
            maintainability_delta=total(scans, "maintainability_delta"),
            seconds=total(rows, "latency_s"),
            mean_seconds=mean(durations) if durations else None,
            tokens=total(
                [
                    r
                    for r in rows
                    if r.get("provider_calls", 0) > r.get("unmetered_requests", 0)
                ],
                "metered_tokens",
            )
            if arm != "ruff"
            else total(rows, "tokens"),
            unmetered_requests=total(rows, "unmetered_requests"),
            provider_calls=total(rows, "provider_calls"),
            cached_responses=total(rows, "cached_responses"),
            repair_evaluated=len(repairs),
            repair_succeeded=sum(repairs) if repairs else None,
            repair_attempts=sum(len(r.get("repair_attempts", [])) for r in rows),
            outcomes=dict(Counter(r["status"] for r in rows)),
            provenance=dict(
                Counter(r["provenance"] for r in rows if r.get("provenance"))
            ),
        )
    return {
        "started": data["started"],
        "complete": data.get("complete", False),
        "fixture_count": data.get("fixture_count"),
        "runtime_mode": data.get("runtime_mode"),
        "model": data.get("model"),
        "arms": arms,
        "cases": [
            {
                k: r.get(k)
                for k in (
                    "fixture",
                    "arm",
                    "status",
                    "reason",
                    "provenance",
                    "verified",
                    "new_security",
                    "net_reduction",
                )
            }
            for r in data["rows"]
        ],
    }


def markdown(data):
    summary = summarize(data)

    def show(value):
        return (
            "Pending"
            if value is None
            else f"{value:.3f}"
            if isinstance(value, float)
            else str(value)
        )

    def rate(n, d):
        return f"{n}/{d} ({n / d:.1%})" if n is not None and d else "Pending"

    lines = [
        "# Refyn benchmark comparison",
        "",
        f"Started {data['started']} with {data['model']}. Runtime mode is {data['runtime_mode']}.",
        "",
        "| Approach | Static scans | Resolved findings | Net reduction | New security (high) | Complexity Δ | Maintainability Δ |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, m in summary["arms"].items():
        lines.append(
            f"| {NAMES[arm]} | {m['candidate_scans']}/{m['fixtures']} | {show(m['resolved'])} | {show(m['net_reduction'])} | {show(m['new_security'])} ({show(m['new_high'])}) | {show(m['complexity_delta'])} | {show(m['maintainability_delta'])} |"
        )
    lines.extend(
        [
            "",
            "| Approach | Sandbox verified | Regression tests passed | Held-out failures | Sandbox repair success | Repair attempts | Total seconds | Metered tokens | Unmetered requests | Fresh requests | Cached responses |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for arm, m in summary["arms"].items():
        lines.append(
            f"| {NAMES[arm]} | {rate(m['verified'], m['sandbox_evaluated'])} | {rate(m['regression_passed'], m['regression_collected'])} | {show(m['heldout_failures'])} | {rate(m['repair_succeeded'], m['repair_evaluated'])} | {m['repair_attempts']} | {show(m['seconds'])} | {show(m['tokens'])} | {show(m['unmetered_requests'])} | {show(m['provider_calls'])} | {show(m['cached_responses'])} |"
        )
    lines.extend(
        [
            "",
            "Sandbox rates use only fixtures with completed sandbox evaluations. Local reviewed executions, when present, contribute regression counts and appear separately in the raw report. Missing evidence stays null. Static totals cover measured fixtures and cannot establish cross-arm uplift on incomplete or different cohorts. Repair attempts preserve initial failures.",
            "",
            "## Fixture outcomes",
            "",
            "| Fixture | Approach | Outcome | Evidence source | Reason |",
            "|---|---|---|---|---|",
        ]
    )
    for row in summary["cases"]:
        lines.append(
            f"| {row['fixture']} | {NAMES[row['arm']]} | {row['status']} | {row['provenance'] or '—'} | {row['reason'] or '—'} |"
        )
    return "\n".join(lines) + "\n"
