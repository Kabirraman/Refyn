"""Trusted entry point baked into benchmark images. Emits evidence for one suite."""

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

os.chdir("/tmp")
os.environ["PYTHONPATH"] = "/case"
os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
compiled = subprocess.run(
    [
        sys.executable,
        "-X",
        "pycache_prefix=/tmp/cache",
        "-m",
        "compileall",
        "-q",
        "/case/subject.py",
    ],
    capture_output=True,
)
suite = sys.argv[1]
if suite not in {"regression", "heldout"}:
    sys.exit(2)
cmd = [
    sys.executable,
    "-m",
    "pytest",
    "-q",
    "-c",
    "/dev/null",
    "-p",
    "no:cacheprovider",
    "-p",
    "pytest_cov.plugin",
    "--junitxml=/tmp/results.xml",
    "--cov=subject",
    "--cov-branch",
    "--cov-report=json:/tmp/coverage.json",
    f"/case/test_{suite}.py",
]
result = subprocess.run(cmd, capture_output=True, text=True)
cases = ET.parse("/tmp/results.xml").findall(".//testcase")
coverage = json.loads(Path("/tmp/coverage.json").read_text())["totals"]
print(
    json.dumps(
        dict(
            runtime=sys.version.split()[0],
            compiled=compiled.returncode == 0,
            exit_code=result.returncode,
            test_ids=sorted((c.get("classname", ""), c.get("name", "")) for c in cases),
            collected=len(cases),
            passed=sum(len(c) == 0 for c in cases),
            skipped=sum(c.find("skipped") is not None for c in cases),
            failed=sum(
                c.find("failure") is not None or c.find("error") is not None
                for c in cases
            ),
            coverage=coverage,
            output=result.stdout[-2048:],
        )
    )
)
