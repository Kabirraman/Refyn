"""Benchmark fixed source pairs with local scanners and without model or runtime calls."""

import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter

from backend.refyn.intelligence import ADAPTERS, analyze
from backend.refyn.static_tools import scan_source
from backend.refyn.verification import compare_scans


# Hand-authored source pairs. Changes are static comparison inputs.
CASES = (
    (
        "python",
        "sample.py",
        "from typing import List\nx: List[int] = []\n",
        "x: list[int] = []\n",
        "ruff",
        "UP006",
    ),
    (
        "javascript",
        "sample.js",
        "function f(){ var x=1; return x; }\n",
        "function f(){ const x=1; return x; }\n",
        "eslint",
        "no-var",
    ),
    (
        "typescript",
        "sample.tsx",
        "const unused: number = 1; export const X=()=> <div/>;\n",
        "export const X=()=> <div/>;\n",
        "eslint",
        "@typescript-eslint/no-unused-vars",
    ),
    (
        "java",
        "Sample.java",
        "class Sample { int f() { int count = 1; return 0; } }\n",
        "class Sample { int f() { return 0; } }\n",
        "pmd",
        "UnusedLocalVariable",
    ),
    (
        "cpp",
        "sample.cpp",
        "int f(){ int a[2]={0,1}; return a[9]; }\n",
        "int f(){ int a[2]={0,1}; return a[1]; }\n",
        "cppcheck",
        "arrayIndexOutOfBounds",
    ),
)


def measure():
    rows = []
    for language, path, old, new, expected_tool, expected_rule in CASES:
        start = perf_counter()
        source, candidate = old.encode(), new.encode()
        parsed = [analyze(path, content) for content in (source, candidate)]
        before, after = [
            scan_source(path, content, language).model_dump()
            for content in (source, candidate)
        ]
        adapter = ADAPTERS[language]
        tools = tuple(
            name for name in adapter.scanners if name != adapter.complexity_scanner
        )
        delta = compare_scans(
            source, candidate, before, after, tools, adapter.complexity_scanner
        )
        status = before["status"].get(expected_tool, "not_applicable")
        detected = (
            any(
                f["tool"] == expected_tool and f["rule"] == expected_rule
                for f in before["findings"]
            )
            if status in {"completed", "partial"}
            else None
        )
        rows.append(
            {
                "language": language,
                "detected_language": parsed[0].language,
                "candidate_syntax": not parsed[1].diagnostics,
                "expected_tool": expected_tool,
                "expected_rule": expected_rule,
                "known_finding_detected": detected,
                "before_scanner_states": before["scanner_states"],
                "after_scanner_states": after["scanner_states"],
                "versions": {**before["versions"], **after["versions"]},
                "before_scanner_notes": before["scanner_notes"],
                "after_scanner_notes": after["scanner_notes"],
                "scanner_deltas": delta,
                "elapsed_ms": round((perf_counter() - start) * 1000),
            }
        )
    return {
        "mode": "static_only",
        "language_detection": sum(
            r["language"] == r["detected_language"] for r in rows
        ),
        "checks": dict(
            Counter(
                state
                for r in rows
                for states in ("before_scanner_states", "after_scanner_states")
                for state in r[states].values()
            )
        ),
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require", action="append", default=[])
    args = parser.parse_args()
    report = measure()
    content = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(content, encoding="utf8")
    else:
        print(content)
    for row in report["cases"]:
        if row["detected_language"] != row["language"] or not row["candidate_syntax"]:
            return 1
        if row["known_finding_detected"] is False or (
            row["expected_tool"] in args.require
            and row["known_finding_detected"] is not True
        ):
            return 1
        if any(
            row["before_scanner_states"].get(tool) not in {"COMPLETED", "PARTIAL"}
            or row["after_scanner_states"].get(tool) not in {"COMPLETED", "PARTIAL"}
            for tool in args.require
            if tool in ADAPTERS[row["language"]].scanners
        ):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
