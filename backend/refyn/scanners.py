"""Analyze bytes as data. Scanner arguments and configuration are operator controlled."""

import json
import os
import subprocess  # nosec B404  # Isolated static scanners use fixed argv.
import sys
from pathlib import Path
from tokenize import TokenError
from typing_extensions import TypedDict
from enum import StrEnum
from pydantic import computed_field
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
    language: str | None = None
    category: str | None = None
    column: int | None = None
    remediation: str | None = None
    fix_available: bool = False


class ComplexityBlock(TypedDict):
    name: str
    line: int
    complexity: int


class Metrics(TypedDict):
    maintainability_index: float | None
    blocks: list[ComplexityBlock]


class ScannerState(StrEnum):
    COMPLETED = "COMPLETED"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    SKIPPED = "SKIPPED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"


class Scan(BaseModel):
    safe_modernizations: list[tuple[str, int]] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    status: dict[str, str] = Field(default_factory=dict)
    metrics: Metrics | None = None
    versions: dict[str, str] = Field(default_factory=dict)
    scanner_notes: dict[str, list[str]] = Field(default_factory=dict)

    @computed_field
    @property
    def scanner_states(self) -> dict[str, ScannerState]:
        return {
            tool: ScannerState(
                "TIMEOUT" if "TimeoutExpired" in value else value.split(":")[0].upper()
            )
            for tool, value in self.status.items()
        }


def scanner_environment(folder):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "LANG"}
    }
    env.update(HOME=folder, USERPROFILE=folder, TEMP=folder, TMP=folder, TMPDIR=folder)
    return env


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
            "bandit": ["-q", "--ignore-nosec", "-f", "json"],
        }.items():
            try:
                p = subprocess.run(  # nosec B603  # Fixed modules and argv analyze bytes in an isolated directory.
                    [sys.executable, "-I", "-m", tool, *args, "source.py"],
                    cwd=folder,
                    env=scanner_environment(folder),
                    shell=False,
                    stdin=subprocess.DEVNULL,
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
                                language="python",
                                category="modernization"
                                if rule.startswith("UP")
                                else "quality",
                                column=item["location"]["column"],
                                fix_available=(item.get("fix") or {}).get(
                                    "applicability"
                                )
                                == "safe",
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
                                language="python",
                                category="security",
                                column=item.get("col_offset", 0) + 1,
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
