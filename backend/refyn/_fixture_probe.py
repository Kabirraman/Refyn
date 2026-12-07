"""Fixed subprocess entry point for individually reviewed Refyn development fixtures."""

import compileall
import json
import sys
from importlib.metadata import version
from pathlib import Path
import time

import pytest
from pytest_cov import plugin as cov_plugin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _coverage_report import parse_coverage  # noqa: E402


class Evidence:
    def __init__(self):
        self.ids = []
        self.counts = dict(
            passed=0, failed=0, errors=0, skipped=0, xfailed=0, xpassed=0
        )
        self.failures = []
        self.collection_errors = []

    def pytest_collection_finish(self, session):
        self.ids = [item.nodeid for item in session.items]

    def pytest_collectreport(self, report):
        if report.failed:
            self.counts["errors"] += 1
            self.failures.append(report.nodeid[:256])
            self.collection_errors.append(report.nodeid[:256])
        elif report.skipped:
            self.counts["skipped"] += 1

    def pytest_runtest_logreport(self, report):
        if hasattr(report, "wasxfail"):
            self.counts["xfailed" if report.skipped else "xpassed"] += 1
        elif report.failed:
            self.counts["failed" if report.when == "call" else "errors"] += 1
            self.failures.append(report.nodeid[:256])
        elif report.skipped:
            self.counts["skipped"] += 1
        elif report.when == "call" and report.passed:
            self.counts["passed"] += 1


def main():
    if sys.prefix == sys.base_prefix:
        raise SystemExit("dedicated virtual environment required")
    if sys.argv[1:] != [f"{sys.version_info.major}.{sys.version_info.minor}"]:
        raise SystemExit(2)
    root = Path.cwd()
    src, tests = root / "source", root / "generated"
    sys.path[:0] = [str(src), str(src / "src")]
    started = time.monotonic()
    compiled = compileall.compile_dir(str(src), quiet=2, force=True)
    evidence = Evidence()
    cov_json = root / "coverage.json"
    code = pytest.main(
        [
            "-q",
            "-c",
            str(root / "pytest.ini"),
            "--rootdir",
            str(root),
            "-p",
            "no:cacheprovider",
            "--cov=" + str(src),
            "--cov-branch",
            "--cov-config=" + str(root / "pytest.ini"),
            "--cov-report=json:" + str(cov_json),
            str(src),
            str(tests),
        ],
        plugins=[evidence, cov_plugin],
    )
    try:
        summary = parse_coverage(json.loads(cov_json.read_text(encoding="utf8")))
    except (OSError, ValueError, TypeError, KeyError):
        summary = None
    result = dict(
        runtime=f"{sys.version_info.major}.{sys.version_info.minor}",
        compiled=compiled,
        exit_code=int(code),
        collected=len(evidence.ids),
        test_ids=evidence.ids,
        coverage=summary["percent"] if summary else None,
        coverage_summary=summary,
        collection_errors=evidence.collection_errors,
        duration_seconds=time.monotonic() - started,
        tool_versions={
            "pytest": version("pytest"),
            "coverage": version("coverage"),
            "pytest-cov": version("pytest-cov"),
        },
        failed_tests=evidence.failures[:100],
        **evidence.counts,
    )
    (root / "receipt.json").write_text(json.dumps(result), encoding="utf8")


if __name__ == "__main__":
    main()
