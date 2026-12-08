"""Credential-free discovery for Settings and the Windows launcher."""

from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path

from .intelligence import ADAPTERS
from .static_tools import TOOLS_HOME, executable


def package_version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def node_package(name):
    path = (
        Path(__file__).resolve().parents[2]
        / "frontend/node_modules"
        / name
        / "package.json"
    )
    try:
        return json.loads(path.read_text(encoding="utf8"))["version"]
    except (OSError, ValueError, KeyError):
        return None


def scanner_inventory():
    pmd_home = Path(os.getenv("REFYN_PMD_HOME", str(TOOLS_HOME / "pmd-bin-7.18.0")))
    semgrep = executable("semgrep")
    cppcheck = executable("cppcheck")
    semgrep_root = TOOLS_HOME / "semgrep-env"
    semgrep_version = (
        next(
            (
                p.name.removeprefix("semgrep-").removesuffix(".dist-info")
                for p in semgrep_root.glob(
                    "Lib/site-packages/semgrep-*.dist-info"
                    if os.name == "nt"
                    else "lib/python*/site-packages/semgrep-*.dist-info"
                )
            ),
            None,
        )
        if semgrep and Path(semgrep).is_relative_to(semgrep_root)
        else None
    )
    pmd_version = next(
        (
            p.stem.removeprefix("pmd-cli-")
            for p in (pmd_home / "lib").glob("pmd-cli-*.jar")
        ),
        None,
    )
    eslint_version = node_package("eslint")
    typescript_version = node_package("typescript-eslint")
    node = executable("node")
    tools = {
        name: {
            "status": "installed"
            if (found := package_version(name))
            else "unavailable",
            "version": found,
        }
        for name in ("ruff", "bandit", "radon", "lizard")
    }
    for name, available, found in (
        ("eslint", node and eslint_version, eslint_version),
        (
            "typescript-eslint",
            node and eslint_version and typescript_version,
            typescript_version,
        ),
        ("pmd", executable("pmd") or (pmd_version and executable("java")), pmd_version),
        (
            "cppcheck",
            cppcheck,
            "2.18.0"
            if cppcheck
            and Path(cppcheck).is_relative_to(TOOLS_HOME / "cppcheck-2.18.0")
            else None,
        ),
        ("semgrep", semgrep, semgrep_version),
    ):
        tools[name] = {
            "status": "installed" if available else "unavailable",
            "version": found if available else None,
        }
    return {
        "tools": tools,
        "languages": {
            name: {
                "scanners": adapter.scanners,
                "runtime": adapter.runtime_verification,
            }
            for name, adapter in ADAPTERS.items()
        },
    }
