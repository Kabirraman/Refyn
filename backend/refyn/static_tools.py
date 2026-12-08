"""Application-controlled static toolchain. Repository bytes enter only as data."""

import json
import os
from pathlib import Path
import subprocess  # nosec B404  # Static tools use fixed arguments and isolated inputs.
from tempfile import TemporaryDirectory

from .intelligence import ADAPTERS
from .scanners import Finding, Scan, scanner_environment, scan_python

TOOLS_HOME = Path(__file__).resolve().parents[2] / ".refyn-local/scanners"


def executable(name):
    override = os.getenv("REFYN_" + name.upper() + "_EXECUTABLE")
    names = (name + ".exe",) if os.name == "nt" else (name,)
    if name == "semgrep" and not override:
        local = (
            TOOLS_HOME
            / "semgrep-env"
            / ("Scripts/semgrep.exe" if os.name == "nt" else "bin/semgrep")
        )
        if local.is_file():
            return str(local)
    if name == "cppcheck" and not override:
        local = sorted((TOOLS_HOME / "cppcheck-2.18.0").rglob("cppcheck.exe"))
        if local:
            return str(local[0])
    candidates = (
        [Path(override)]
        if override
        else [Path(folder) / entry for folder in os.get_exec_path() for entry in names]
    )
    return next(
        (
            str(p)
            for p in candidates
            if p.is_absolute()
            and p.is_file()
            and (os.name != "nt" or p.suffix.lower() == ".exe")
            and os.access(p, os.X_OK)
        ),
        None,
    )


def run_tool(command, directory, accepted, *, xml=False):
    env = scanner_environment(directory)
    env.update(SEMGREP_SEND_METRICS="off", SEMGREP_ENABLE_VERSION_CHECK="0")
    result = subprocess.run(  # nosec B603  # Fixed tool arguments and a neutral temporary source path.
        command,
        cwd=directory,
        env=env,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
    )
    if (
        result.returncode not in accepted
        or max(len(result.stdout), len(result.stderr)) > 2_000_000
    ):
        raise ValueError("scanner output unavailable")
    return result.stderr if xml else json.loads(result.stdout)


def eslint(file, directory, language):
    node = executable("node")
    script = Path(__file__).resolve().parents[2] / "scripts/static-eslint.mjs"
    if not node or not (script.parent.parent / "frontend/node_modules/eslint").is_dir():
        raise FileNotFoundError("Refyn Node scanner toolchain unavailable")
    evidence = run_tool([node, str(script), file.name, language], directory, (0,))
    rows = (
        (
            r["ruleId"] or "syntax",
            r["line"],
            r["column"],
            r["message"],
            "error" if r["severity"] == 2 else "warning",
            r["fix"],
        )
        for r in evidence["results"]
    )
    return evidence["version"], rows


def pmd(file, directory, _language):
    binary = executable("pmd")
    launcher = [binary] if binary else []
    pmd_home = Path(os.getenv("REFYN_PMD_HOME", str(TOOLS_HOME / "pmd-bin-7.18.0")))
    if not launcher and pmd_home.is_absolute() and (pmd_home / "lib").is_dir():
        java = executable("java")
        if java:
            launcher = [
                java,
                "-cp",
                str(pmd_home / "lib/*"),
                "net.sourceforge.pmd.cli.PmdCli",
            ]
    if not launcher:
        raise FileNotFoundError("PMD unavailable")
    rules = ",".join(
        f"category/java/{category}.xml/{rule}"
        for category, rule in (
            ("bestpractices", "UnusedLocalVariable"),
            ("design", "CyclomaticComplexity"),
            ("errorprone", "EmptyCatchBlock"),
            ("codestyle", "UnnecessaryImport"),
        )
    )
    evidence = run_tool(
        [
            *launcher,
            "check",
            "--no-cache",
            "--no-progress",
            "-d",
            file.name,
            "-R",
            rules,
            "-f",
            "json",
        ],
        directory,
        (0, 4),
    )
    if evidence.get("processingErrors") or evidence.get("configurationErrors"):
        raise ValueError("PMD analysis incomplete")
    return evidence.get("pmdVersion"), (
        (
            r["rule"],
            r["beginline"],
            r["begincolumn"],
            r["description"],
            "warning",
            False,
        )
        for entry in evidence["files"]
        for r in entry["violations"]
    )


def semgrep(file, directory, _language):
    binary = executable("semgrep")
    if not binary:
        raise FileNotFoundError("Semgrep unavailable")
    rules = Path(__file__).resolve().parents[2] / "scripts/static-semgrep.json"
    result = run_tool(
        [
            binary,
            "scan",
            "--config",
            str(rules),
            "--json",
            "--metrics=off",
            "--disable-version-check",
            "--no-git-ignore",
            "--disable-nosem",
            "--no-rewrite-rule-ids",
            "--jobs=1",
            file.name,
        ],
        directory,
        (0,),
    )
    if result.get("errors"):
        raise ValueError("Semgrep analysis incomplete")
    return result.get("version"), (
        (
            r["check_id"],
            r["start"]["line"],
            r["start"]["col"],
            r["extra"]["message"],
            r["extra"]["severity"].lower(),
            False,
        )
        for r in result["results"]
    )


def cppcheck(file, directory, _language):
    from defusedxml.ElementTree import fromstring

    binary = executable("cppcheck")
    if not binary:
        raise FileNotFoundError("Cppcheck unavailable")
    xml = run_tool(
        [
            binary,
            "--xml",
            "--xml-version=2",
            "--enable=warning,style,performance,portability,information",
            "--language=c++",
            "--std=c++17",
            "--max-configs=1",
            file.name,
        ],
        directory,
        (0,),
        xml=True,
    )
    root = fromstring(xml)
    engine = root.find("cppcheck")
    rows, notes = [], []
    for error in root.findall("errors/error"):
        location = error.find("location")
        if error.get("id") == "checkersReport" and location is None:
            notes.append(error.get("msg", "Cppcheck checker coverage summary"))
            continue
        rows.append(
            (
                error.get("id"),
                int(location.get("line", "1")) if location is not None else 1,
                int(location.get("column", "1")) if location is not None else None,
                error.get("msg"),
                error.get("severity"),
                False,
            )
        )
    return (engine.get("version") if engine is not None else None, rows, notes)


TOOLS = {"eslint": eslint, "pmd": pmd, "semgrep": semgrep, "cppcheck": cppcheck}


def scan_source(path, source, language):
    if language == "python":
        return scan_python(path, source)
    report = Scan()
    with TemporaryDirectory() as directory:
        file = Path(directory) / ("source" + Path(path).suffix.lower())
        file.write_bytes(source)
        for name in ADAPTERS[language].scanners:
            try:
                if name == "lizard":
                    from lizard import analyze_file
                    from importlib.metadata import version

                    functions = analyze_file(str(file)).function_list
                    report.metrics = {
                        "maintainability_index": None,
                        "blocks": [
                            {
                                "name": f.long_name,
                                "line": f.start_line,
                                "complexity": f.cyclomatic_complexity,
                            }
                            for f in functions
                        ],
                    }
                    tool_version, rows = version("lizard"), []
                elif name == "cppcheck":
                    tool_version, rows, notes = cppcheck(file, directory, language)
                    if notes:
                        report.scanner_notes[name] = notes
                else:
                    tool_version, rows = TOOLS[name](file, directory, language)
                report.findings.extend(
                    Finding(
                        tool=name,
                        rule=rule,
                        path=path,
                        line=line or 1,
                        column=column,
                        severity=severity,
                        message=message,
                        language=language,
                        category="security" if name == "semgrep" else "quality",
                        fix_available=fix,
                    )
                    for rule, line, column, message, severity, fix in rows
                )
                if tool_version:
                    report.versions[name] = tool_version
                report.status[name] = "partial" if name == "cppcheck" else "completed"
            except (FileNotFoundError, ModuleNotFoundError):
                report.status[name] = "unavailable"
            except subprocess.TimeoutExpired:
                report.status[name] = "timeout"
            except (OSError, ValueError, KeyError, TypeError, SyntaxError):
                report.status[name] = "failed"
    return report
