"""Analyze bytes as data. Scanner arguments and configuration are operator controlled."""

import json
import subprocess
import sys
from pathlib import Path
from tokenize import TokenError
from typing_extensions import TypedDict
from tempfile import TemporaryDirectory

from pydantic import BaseModel, Field
from radon.complexity import cc_visit
from radon.metrics import mi_visit


class Finding(BaseModel):
    tool: str
    rule: str
    path: str
    line: int
    severity: str
    message: str
    confidence: str | None = None


class ComplexityBlock(TypedDict):
    name: str
    line: int
    complexity: int


class Metrics(TypedDict):
    maintainability_index: float
    blocks: list[ComplexityBlock]


class Scan(BaseModel):
    safe_modernizations: list[tuple[str, int]] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    status: dict[str, str] = Field(default_factory=dict)
    metrics: Metrics | None = None


def scan_python(path: str, source: bytes) -> Scan:
    report = Scan()
    with TemporaryDirectory() as folder:
        # Neutral filename prevents repository configuration or plugin imports.
        (Path(folder) / "source.py").write_bytes(source)
        for tool, args in {
            "ruff": [
                "check",
                "--isolated",
                "--no-cache",
                "--select",
                "E4,E7,E9,F,UP",
                "--target-version",
                "py312",
                "--output-format",
                "json",
            ],
            "bandit": ["-q", "-f", "json"],
        }.items():
            try:
                p = subprocess.run(
                    [sys.executable, "-I", "-m", tool, *args, "source.py"],
                    cwd=folder,
                    capture_output=True,
                    timeout=30,
                )
                if p.returncode not in (0, 1):
                    raise ValueError("tool failure")
                data = json.loads(p.stdout)
                if tool == "bandit" and data["errors"]:
                    raise ValueError("scan incomplete")
                entries = []
                for item in data if tool == "ruff" else data["results"]:
                    if tool == "ruff":
                        rule = item.get("code") or "invalid-syntax"
                        if (
                            rule.startswith("UP")
                            and (item.get("fix") or {}).get("applicability") == "safe"
                        ):
                            report.safe_modernizations.append(
                                (rule, item["location"]["row"])
                            )
                        entries.append(
                            Finding(
                                tool=tool,
                                rule=rule,
                                line=item["location"]["row"],
                                message=item["message"],
                                severity="warning",
                                path=path,
                            )
                        )
                    else:
                        entries.append(
                            Finding(
                                tool=tool,
                                rule=item["test_id"],
                                line=item["line_number"],
                                message=item["issue_text"],
                                severity=item["issue_severity"].lower(),
                                confidence=item["issue_confidence"].lower(),
                                path=path,
                            )
                        )
                report.findings.extend(entries)
                report.status[tool] = "completed"
            except (
                ValueError,
                KeyError,
                TypeError,
                OSError,
                subprocess.TimeoutExpired,
            ) as exc:
                report.status[tool] = "failed: " + type(exc).__name__
    try:
        text = source.decode("utf8")
        report.metrics = {
            "maintainability_index": mi_visit(text, True),
            "blocks": [
                {"name": b.fullname, "line": b.lineno, "complexity": b.complexity}
                for b in cc_visit(text)
            ],
        }
        report.status["radon"] = "completed"
    except (SyntaxError, ValueError, RecursionError, TokenError) as exc:
        report.status["radon"] = "failed: " + type(exc).__name__
    return report
