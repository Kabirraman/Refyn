"""Standalone Coverage.py JSON decoder usable by the 3.10 and 3.12 probes."""

import math


def parse_coverage(document):
    if document.get("meta", {}).get("branch_coverage") is not True:
        raise ValueError("branch coverage missing")
    totals = document["totals"]
    fields = ("covered_lines", "num_statements", "covered_branches", "num_branches")
    counts = {k: totals[k] for k in fields}
    if any(type(v) is not int or v < 0 for v in counts.values()):
        raise ValueError("invalid coverage counts")
    if (
        counts["covered_lines"] > counts["num_statements"]
        or counts["covered_branches"] > counts["num_branches"]
    ):
        raise ValueError("inconsistent coverage counts")
    denominator = counts["num_statements"] + counts["num_branches"]
    percent = totals["percent_covered"]
    if (
        not denominator
        or not isinstance(percent, (int, float))
        or not math.isfinite(percent)
    ):
        raise ValueError("coverage unavailable")
    expected = (
        100 * (counts["covered_lines"] + counts["covered_branches"]) / denominator
    )
    if not math.isclose(percent, expected, abs_tol=0.01):
        raise ValueError("inconsistent coverage percentage")
    return dict(
        counts,
        percent=float(percent),
        branch_percent=(
            100 * counts["covered_branches"] / counts["num_branches"]
            if counts["num_branches"]
            else None
        ),
    )
