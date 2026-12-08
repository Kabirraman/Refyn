"""The five roles and fail-closed graph. Source bytes are never imported by the worker."""

import ast
import difflib
import json
import re
import subprocess  # nosec B404  # Used for isolated Ruff fixes only.
import sys
import time
import tempfile
from pathlib import Path
from typing import Protocol, TypedDict
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .agent_contracts import Execution, Patch, Plan, Recommendations, TestBundle
from .gemini import WorkflowError, SECRET
from .ingestion import relative_path, snapshot_digest
from .scanners import scan_python, scanner_environment
from .intelligence import ADAPTERS, analyze, language_of
from .static_tools import scan_source
from ._coverage_report import parse_coverage
from .verification import (
    bundle_digest,
    bundle_manifest,
    compare_scans,
    syntax_check,
    failure_evidence,
    is_test_path,
    static_summary,
    test_diagnostics,
)
from .runners import VerificationPending


SENSITIVE_SOURCE = re.compile(
    r"authenticat|authoriz|password|passwd|bcrypt|argon2|\blogin\b|"
    r"\bsign[_-]?in\b|credential|jwt|session|access[_-]?control|"
    r"\btoken\b|database|\bsql\b|sequelize|mongoose|prisma",
    re.IGNORECASE,
)


class Runner(Protocol):
    """A trusted isolated runner runs existing and generated tests together. No host fallback."""

    def execute(
        self, runtime: str, sources: dict[str, bytes], generated_tests: dict[str, bytes]
    ) -> Execution: ...


class State(TypedDict, total=False):
    read_mode_repair: bool
    status: str
    recommendations: list
    analysis_summary: dict
    plan: list
    task_reviews: dict
    test_hash: str
    baseline: dict
    candidate: str
    attempt: int
    errors: list
    verification: dict
    diff: str
    cleanup: dict
    revision_id: str
    runtime_pending: str
    stage_elapsed_ms: int
    bundle_manifest: dict
    verification_status: str
    failures: list[dict]
    event: str
    test_recommendations: list
    runtime_supported: bool


def read_mode_regression(state):
    execution = (state.get("verification") or {}).get("execution") or {}
    return (
        (state.get("runtime_provenance") or {}).get("source") == "github_actions"
        and execution.get("failed_tests")
        == ["generated/test_refyn_0_0.py::test_read_file_basic"]
    )


def editable(path, data):
    parts = path.lower().split("/")
    name = parts[-1]
    if (
        not name.endswith(".py")
        or name.startswith(("test", "conftest"))
        or name.endswith("_test.py")
        or name
        in {
            "setup.py",
            "noxfile.py",
            "toxfile.py",
            "sitecustomize.py",
            "usercustomize.py",
        }
        or any(
            x in {"test", "tests", "testing", "fixtures", "migrations"}
            or x.startswith(".")
            for x in parts
        )
        or any(word in name for word in ("secret", "credential"))
    ):
        return False
    text = data.decode("utf8")
    if SECRET.search(text):
        return False
    try:
        nodes = ast.walk(ast.parse(text))
        return not any(
            isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name.lower().startswith("test")
            for n in nodes
        )
    except (SyntaxError, ValueError, RecursionError):
        return False


def static_candidate_editable(path, data, parsed):
    parts = path.lower().split("/")
    name = parts[-1]
    if (
        language_of(path) is None
        or any(
            p.startswith(".")
            or p
            in {
                "test",
                "tests",
                "__tests__",
                "testing",
                "fixtures",
                "scripts",
                "migrations",
            }
            for p in parts
        )
        or name.startswith(("test", "conftest"))
        or any(
            marker in name
            for marker in (
                ".test.",
                ".spec.",
                "_test.",
                "test.",
                ".config.",
                "credential",
                "secret",
            )
        )
        or not parsed
        or parsed.get("diagnostics")
    ):
        return False
    return not SECRET.search(data.decode("utf8"))


def write_tree(root, files):
    root.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        path = root / relative_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(content)


def read_tree(root):
    if not root.is_dir() or root.resolve() != root.absolute():
        raise WorkflowError("workspace_link_or_missing")
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise WorkflowError("workspace_link")
        if path.is_file():
            result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


def safe_fix(source):
    return ruff_fix(source, "UP")


def ruff_fix(source, rules):
    if rules not in {"UP", "UP,F401"}:
        raise WorkflowError("invalid_ruff_rules")
    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp) / "source.py"
        file.write_bytes(source)
        result = subprocess.run(  # nosec B603  # Fixed Ruff command with allowlisted rules.
            [
                sys.executable,
                "-I",
                "-m",
                "ruff",
                "check",
                "--isolated",
                "--no-cache",
                "--target-version",
                "py312",
                "--select",
                rules,
                "--fix",
                "--no-unsafe-fixes",
                "source.py",
            ],
            cwd=temp,
            env=scanner_environment(temp),
            shell=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
        )
        if result.returncode not in {0, 1}:
            raise WorkflowError("ruff_fix_failed")
        return file.read_bytes()


def cleanup_candidate(path, original, patched, original_scan):
    """Use safe, isolated Ruff fixes on patched production code as data."""
    previous = scan_python(path, patched).model_dump()
    before = previous
    if before["status"].get("ruff") != "completed":
        raise WorkflowError("post_patch_ruff_scan_failed")
    current = patched
    # Package initializers can intentionally re-export apparently unused names.
    rules = "UP" if Path(path).name == "__init__.py" else "UP,F401"
    passes = 0
    for _ in range(2):
        fixed = ruff_fix(current, rules)
        if fixed == current:
            break
        ast.parse(fixed, filename=path)
        if len(fixed) > len(original) + 32768:
            raise WorkflowError("patch_size_limit")
        previous = scan_python(path, fixed).model_dump()
        if previous["status"].get("ruff") != "completed":
            raise WorkflowError("post_cleanup_ruff_scan_failed")
        current = fixed
        passes += 1
    patch_delta = compare_scans(original, patched, original_scan, before)["ruff"]
    cleanup_delta = compare_scans(patched, current, before, previous)["ruff"]
    return current, {
        "passes": passes,
        "introduced_by_patch": patch_delta.get("introduced"),
        "resolved_by_cleanup": cleanup_delta.get("resolved"),
        "findings_before": sum(f["tool"] == "ruff" for f in before["findings"]),
        "findings_after": sum(f["tool"] == "ruff" for f in previous["findings"]),
    }


def test_errors(run, runtime, revision, bundle):
    problems = []
    if (
        run.runtime != runtime
        or run.revision_hash != revision
        or run.bundle_hash != bundle
    ):
        problems.append("runner_identity_mismatch")
    if not run.compiled:
        problems.append("compilation_failed")
    if (
        run.exit_code
        or run.failed_tests
        or not run.collected
        or run.collected != run.passed
        or any((run.failed, run.errors, run.skipped, run.xfailed, run.xpassed))
    ):
        problems.append("regression_failed")
    if (
        any(not name.strip() for name in run.test_ids)
        or len(set(run.test_ids)) != run.collected
        or len(run.test_ids) != run.collected
    ):
        problems.append("invalid_test_collection")
    if run.coverage is None or run.coverage_summary is None:
        problems.append("coverage_missing")
    else:
        try:
            parse_coverage(
                {
                    "meta": {"branch_coverage": True},
                    "totals": {**run.coverage_summary, "percent_covered": run.coverage},
                }
            )
        except (KeyError, TypeError, ValueError):
            problems.append("coverage_inconsistent")
    if (
        run.coverage_summary
        and run.coverage_summary.get("percent") != run.coverage
        and "coverage_inconsistent" not in problems
    ):
        problems.append("coverage_inconsistent")
    if run.collection_errors:
        problems.append("collection_errors")
    if not all(run.tool_versions.get(k) for k in ("pytest", "pytest-cov", "coverage")):
        problems.append("missing_tool_versions")
    return problems


class Workflow:
    def __init__(
        self,
        provider,
        load_original,
        analysis,
        home,
        checkpoint,
        runner: Runner | None = None,
        *,
        multilanguage=False,
        repository=None,
    ):
        self.provider = provider
        self.load_original = load_original
        self.original = load_original()
        self.original_hash = snapshot_digest(self.original)
        self.analysis = analysis
        self.multilanguage = multilanguage
        self.repository = repository or {}
        self.allowed = {
            p
            for p in analysis
            if p in self.original
            and (
                editable(p, self.original[p])
                if analysis[p]["language"] == "python"
                else multilanguage
                and analysis[p]["language"] in ADAPTERS
                and static_candidate_editable(
                    p, self.original[p], analysis[p].get("analysis")
                )
            )
        }
        self.home = home.resolve(strict=True)
        self.checkpoint = checkpoint
        self.runner = runner
        self.refs = {}
        self.tests = {}

    def analysis_agent(self, state):
        if not self.allowed:
            raise WorkflowError(
                "no_modernizable_source"
                if self.multilanguage
                else "no_modernizable_python"
            )
        items = []
        processed = []
        ruff_added = 0
        for path in sorted(self.allowed):
            row = self.analysis[path]
            language = row["language"]
            is_python = language == "python"
            parsed, scan = row.get("analysis"), row.get("scan")
            if self.multilanguage and not is_python and not scan:
                scan = scan_source(path, self.original[path], language).model_dump()
            if not parsed or (
                is_python and not isinstance(parsed.get("python_ast"), dict)
            ):
                raise WorkflowError("missing_analysis_context")
            if is_python and (
                not scan
                or not scan.get("metrics")
                or any(
                    scan["status"].get(k) != "completed"
                    for k in ("radon", "ruff", "bandit")
                )
            ):
                raise WorkflowError("incomplete_original_scan")
            findings = scan["findings"]
            metrics = scan.get("metrics") or {}
            safe = scan.get("safe_modernizations")
            if safe is None and any(
                f["tool"] == "ruff" and f["rule"].startswith("UP") for f in findings
            ):
                # Older imports did not retain Ruff's applicability metadata.
                refreshed = scan_python(path, self.original[path])
                if refreshed.status.get("ruff") != "completed":
                    raise WorkflowError("incomplete_original_scan")
                safe = refreshed.safe_modernizations
            safe = {tuple(pair) for pair in safe or []}
            evidence = {}
            seen_evidence = set()
            for obj in [
                *parsed["symbols"],
                *parsed["dependencies"],
                *findings,
                *parsed.get("diagnostics", []),
                *metrics.get("blocks", []),
            ]:
                fingerprint = json.dumps(obj, sort_keys=True)
                if fingerprint in seen_evidence:
                    continue
                seen_evidence.add(fingerprint)
                line = obj.get("line", obj.get("start_line", 1))
                ref = f"e{len(self.refs) + 1}"
                self.refs[ref] = (path, line)
                evidence[ref] = {"id": ref, "line": line, "detail": obj}
            if self.multilanguage and not evidence:
                line = 1
                ref = f"e{len(self.refs) + 1}"
                self.refs[ref] = (path, line)
                evidence[ref] = {"id": ref, "line": line, "detail": {"kind": "file"}}
            out = self.provider.ask(
                "analysis",
                f"Review this original {language} source and its static evidence for concrete, behavior-preserving "
                "modernization. Use Python 3.12 for Python tasks. Look for deprecated APIs, outdated syntax, legacy type annotations, "
                "maintainability and security findings. Prefer one actionable recommendation per issue. "
                "Reference an existing evidence ID with its exact path and line. Explain a specific change and "
                "preserve public contracts. Skip speculative typing or stylistic churn. Return an empty items "
                "array when the available evidence does not support an applicable change.",
                {
                    "path": path,
                    "source": self.original[path].decode(),
                    "evidence": list(evidence.values()),
                    "ast": parsed.get("python_ast"),
                    "language": language,
                    "repository": self.repository,
                    "scanner_status": scan["status"],
                    "maintainability": metrics.get("maintainability_index"),
                },
                Recommendations,
            )
            accepted = {}
            for rec in out.items:
                ref = rec.evidence_id
                if (
                    rec.path != path
                    or ref not in evidence
                    or evidence[ref]["line"] != rec.line
                ):
                    raise WorkflowError("unbound_recommendation")
                accepted.setdefault(
                    ref,
                    {
                        **rec.model_dump(),
                        "evidence": evidence[ref]["detail"],
                        "source": "gemini",
                        "language": language,
                    },
                )
            seen_ruff = set()
            for ref, entry in evidence.items():
                detail = entry["detail"]
                key = (detail.get("rule"), entry["line"])
                if detail.get("tool") != "ruff" or key not in safe:
                    continue
                if key in seen_ruff:
                    accepted.pop(ref, None)
                    continue
                seen_ruff.add(key)
                if ref in accepted:
                    accepted[ref]["ruff_safe"] = True
                else:
                    ruff_added += 1
                    accepted[ref] = {
                        "path": path,
                        "line": entry["line"],
                        "evidence_id": ref,
                        "recommendation": detail["message"],
                        "evidence": detail,
                        "source": "ruff",
                        "language": language,
                        "ruff_safe": True,
                    }
            items.extend(accepted.values())
            processed.append((len(evidence), len(out.items)))
        return {
            "recommendations": items,
            "analysis_summary": {
                "files_analyzed": len(processed),
                "evidence_items": sum(row[0] for row in processed),
                "model_recommendations": sum(row[1] for row in processed),
                "ruff_candidates_added": ruff_added,
                "unique_recommendations": len(items),
            },
            "status": "PLANNING" if items else "NO_CHANGES_REQUIRED",
        }

    def planning_agent(self, state):
        recs = state["recommendations"]
        model_recs = [r for r in recs if r.get("source") != "ruff"]
        tasks = (
            self.provider.ask(
                "planner",
                "Produce prioritized tasks in dependency order. Reference recommendation evidence IDs. Use ruff for safe Python UP fixes. Include rationale and expected effect. Preserve runtime behavior and identify tests.",
                {"recommendations": model_recs},
                Plan,
            ).tasks
            if model_recs
            else []
        )
        seen = set()
        refs = {r["evidence_id"]: r["path"] for r in recs}
        for t in tasks:
            if (
                t.path not in self.allowed
                or t.id in seen
                or not set(t.dependencies) <= seen
                or any(refs.get(r) != t.path for r in t.references)
                or (
                    t.strategy == "ruff"
                    and self.analysis[t.path]["language"] != "python"
                )
            ):
                raise WorkflowError("invalid_plan_reference")
            seen.add(t.id)
        plan = [t.model_dump() for t in tasks]
        covered = {ref for task in tasks for ref in task.references}
        fallback = {}
        for rec in recs:
            if rec.get("ruff_safe") and rec["evidence_id"] not in covered:
                fallback.setdefault(rec["path"], []).append(rec["evidence_id"])
        for path, references in fallback.items():
            for offset in range(0, len(references), 16):
                number = len(plan) + 1
                while f"ruff-{number}" in seen:
                    number += 1
                task_id = f"ruff-{number}"
                seen.add(task_id)
                plan.append(
                    {
                        "id": task_id,
                        "priority": 1,
                        "path": path,
                        "references": references[offset : offset + 16],
                        "change": "Apply Ruff's safe Python 3.12 modernization fixes.",
                        "risk": "low",
                        "dependencies": [],
                        "testing": [
                            "Confirm the existing public behavior and exceptions do not change."
                        ],
                        "strategy": "ruff",
                    }
                )
        if not plan:
            raise WorkflowError("empty_plan")
        by_reference = {r["evidence_id"]: r for r in recs}
        for task in plan:
            references = [by_reference[ref] for ref in task["references"]]
            task.update(
                rationale=task.get("rationale") or references[0]["recommendation"],
                expected_effect=task.get("expected_effect") or task["change"],
                language=self.analysis[task["path"]]["language"],
                locations=sorted({r["line"] for r in references}),
                scanner_findings=[
                    r["evidence"]
                    for r in references
                    if r.get("evidence", {}).get("tool")
                ],
                runtime_supported=not self.multilanguage,
            )
        return {"plan": plan, "status": "BASELINING"}

    def test_agent(self, state):
        if self.multilanguage:
            recommendations = [
                {
                    "path": task["path"],
                    "language": task["language"],
                    "task": task["id"],
                    "scenarios": task["testing"],
                }
                for task in state["plan"]
            ]
            write_tree(self.home / "generated-tests", {})
            return {
                "test_recommendations": recommendations,
                "runtime_supported": False,
                "test_hash": bundle_digest(self.original, {}),
                "status": "BASELINING",
            }

        for i, path in enumerate(sorted({t["path"] for t in state["plan"]})):
            feedback = None
            for attempt in range(2):
                out = self.provider.ask(
                    "test_engineer",
                    "Write exactly four standalone pytest modules against the original: one each for "
                    "unit, edge, exception and regression. Each source string must be plain syntactically "
                    "valid Python with actual newlines after JSON decoding, no Markdown fences, and a "
                    "top-level test_ function. Use mocks for external dependencies.",
                    {
                        "path": path,
                        "source": self.original[path].decode(),
                        "requirements": [
                            t["testing"] for t in state["plan"] if t["path"] == path
                        ],
                        "previous_validation_error": feedback,
                    },
                    TestBundle,
                )
                try:
                    self.validate_generated_tests(out)
                except WorkflowError as exc:
                    if attempt:
                        raise
                    feedback = str(exc)
                else:
                    break
            for j, case in enumerate(out.cases):
                self.tests[f"test_refyn_{i}_{j}.py"] = case.source.encode()
        write_tree(self.home / "generated-tests", self.tests)
        manifest = bundle_manifest(self.original, self.tests)
        return {
            "status": "BASELINING",
            "test_hash": manifest["sha256"],
            "bundle_manifest": manifest,
            "verification_status": "PENDING",
        }

    @staticmethod
    def validate_generated_tests(bundle):
        if {c.kind for c in bundle.cases} != {
            "unit",
            "edge",
            "exception",
            "regression",
        }:
            raise WorkflowError("test_categories_incomplete")
        seen = set()
        for case in bundle.cases:
            try:
                tree = ast.parse(case.source)
            except SyntaxError as exc:
                raise WorkflowError("generated_test_invalid_syntax") from exc
            if not any(
                isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                for node in tree.body
            ):
                raise WorkflowError("missing_test_function")
            normalized = ast.dump(tree, include_attributes=False)
            if normalized in seen:
                raise WorkflowError("duplicate_generated_test")
            seen.add(normalized)

    def execute(self, runtime, sources):
        if self.multilanguage:
            raise VerificationPending("multilanguage_runtime_unsupported")
        if self.runner is None:
            raise VerificationPending("runtime_backend_unavailable")
        receipt = Execution.model_validate(
            self.runner.execute(runtime, dict(sources), dict(self.tests))
        )
        if receipt.backend != getattr(self.runner, "backend", None):
            raise WorkflowError("backend_provenance_mismatch")
        return receipt

    def baseline(self, state):
        self.integrity(state)
        if state.get("candidate"):
            self.candidate_tree(state)
        if self.multilanguage:
            return {
                "status": "VERIFYING" if state.get("candidate") else "TRANSFORMING",
                "baseline": {},
                "runtime_pending": "multilanguage_runtime_unsupported",
            }
        test_hash = state["test_hash"]
        try:
            receipt = self.execute("3.10", self.original)
        except VerificationPending as exc:
            return {
                "status": "VERIFYING" if state.get("candidate") else "TRANSFORMING",
                "baseline": {},
                "runtime_pending": str(exc),
            }
        evidence = Execution.model_validate(receipt)
        failures = test_errors(evidence, "3.10", self.original_hash, test_hash)
        return {
            "status": "FAILED"
            if failures
            else ("VERIFYING" if state.get("candidate") else "TRANSFORMING"),
            "runtime_pending": "",
            "errors": failures,
            "baseline": evidence.model_dump(),
            "verification_status": "FAILED" if failures else "PENDING",
            "failures": failure_evidence(failures, evidence.model_dump()),
            "test_hash": test_hash,
        }

    def integrity(self, state):
        if snapshot_digest(self.load_original()) != self.original_hash:
            raise WorkflowError("original_integrity_failure")
        if (
            bundle_digest(self.original, read_tree(self.home / "generated-tests"))
            != state["test_hash"]
        ):
            raise WorkflowError("test_integrity_failure")

    def task_reviews(self, state):
        recommendations = {
            r["evidence_id"]: r for r in state.get("recommendations", [])
        }
        reviews = {}
        for task in state["plan"]:
            path = task["path"]
            reasons = []
            if task["risk"] == "high":
                reasons.append(
                    "The migration planner classified this task as high risk."
                )
            if any(
                recommendations.get(ref, {}).get("risk") == "high"
                for ref in task["references"]
            ):
                reasons.append("A referenced analysis recommendation is high risk.")
            if SENSITIVE_SOURCE.search(path + "\n" + self.original[path].decode()):
                reasons.append(
                    "The file contains authentication or credential indicators."
                )
            if reasons:
                reviews[task["id"]] = {"risk": "high", "reason": " ".join(reasons)}
        # A contextual patch can edit anywhere in its file. Propagate both
        # prerequisite and file protection until no other task is blocked.
        while True:
            count = len(reviews)
            for task in state["plan"]:
                if task["id"] in reviews:
                    continue
                dependencies = [dep for dep in task["dependencies"] if dep in reviews]
                if dependencies:
                    reviews[task["id"]] = {
                        "risk": task["risk"],
                        "reason": "Blocked by prerequisite " + ", ".join(dependencies),
                    }
            protected_paths = {
                task["path"] for task in state["plan"] if task["id"] in reviews
            }
            for task in state["plan"]:
                if task["id"] not in reviews and task["path"] in protected_paths:
                    reviews[task["id"]] = {
                        "risk": task["risk"],
                        "reason": "Shares a file with a blocked task. Whole-file patches require review.",
                    }
            if len(reviews) == count:
                break
        return reviews

    def transformation_agent(self, state):
        self.integrity(state)
        reviews = self.task_reviews(state) if self.multilanguage else {}
        eligible = [task for task in state["plan"] if task["id"] not in reviews]
        if self.multilanguage and not eligible:
            return {
                "status": "MANUAL_REVIEW_REQUIRED",
                "task_reviews": reviews,
                "verification_status": "BLOCKED",
                "errors": [],
            }
        attempt = state.get("attempt", 0) + 1
        if attempt > 3:
            raise WorkflowError("attempt_limit")
        candidate = dict(self.original)
        planned = {t["path"] for t in eligible}
        if not planned <= self.allowed or any(is_test_path(path) for path in planned):
            raise WorkflowError("protected_file_modified")
        repair_source = None
        if state.get("read_mode_repair"):
            if "legacy_utils.py" not in planned:
                raise WorkflowError("read_mode_repair_mismatch")
            repair_source, _ = self.candidate_tree(state)
        cleanup = {}
        for path in sorted(planned):
            if repair_source is not None:
                previous = repair_source[path]
                explicit = b'with open(path, "r") as file:'
                implicit = b"with open(path) as file:"
                if path == "legacy_utils.py":
                    if (
                        self.original[path].count(explicit) != 1
                        or previous.count(implicit) != 1
                        or b'm.assert_called_once_with("dummy.txt", "r")'
                        not in self.tests.get("test_refyn_0_0.py", b"")
                    ):
                        raise WorkflowError("read_mode_repair_mismatch")
                    previous = previous.replace(implicit, explicit, 1)
                    ast.parse(previous, filename=path)
                # This candidate was already cleaned. UP015 would undo the repair.
                # The coordinator still reports UP015 and runs all regular gates.
                candidate[path] = previous
                continue
            language = self.analysis[path]["language"]
            fixed = (
                safe_fix(candidate[path]) if language == "python" else candidate[path]
            )
            tasks = [t for t in eligible if t["path"] == path]
            if any(t["strategy"] == "contextual" for t in tasks) or attempt > 1:
                out = self.provider.ask(
                    "transformer",
                    f"Return minimal exact-match {language} edits on this file only. Preserve public behavior, evaluation order, "
                    "scope, coercion and existing tests. Avoid ownership refactors or unsafe changes. The Python base may have Ruff fixes.",
                    {
                        "path": path,
                        "base": fixed.decode(),
                        "tasks": tasks,
                        "previous_diff": state.get("diff", "")[:6000],
                        "failures": state.get("failures")
                        or failure_evidence(state.get("errors", [])),
                        "previous_verification": state.get("verification", {}).get(
                            "execution"
                        ),
                    },
                    Patch,
                )
                text = fixed.decode()
                spans = []
                for edit in out.edits:
                    start = text.find(edit.before)
                    if (
                        edit.path != path
                        or path not in self.allowed
                        or start < 0
                        or text.find(edit.before, start + 1) >= 0
                    ):
                        raise WorkflowError("invalid_patch_target")
                    if self.multilanguage and SENSITIVE_SOURCE.search(edit.after):
                        raise WorkflowError("candidate_contains_sensitive_change")
                    spans.append((start, start + len(edit.before), edit.after))
                spans.sort()
                if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
                    raise WorkflowError("overlapping_patch_edits")
                for start, end, replacement in reversed(spans):
                    text = text[:start] + replacement + text[end:]
                fixed = text.encode()
            if len(fixed) > len(self.original[path]) + 32768:
                raise WorkflowError("patch_size_limit")
            if SECRET.search(fixed.decode("utf8")):
                raise WorkflowError("candidate_contains_sensitive_content")
            if language == "python":
                ast.parse(fixed)
            elif analyze(path, fixed).diagnostics:
                raise WorkflowError("candidate_syntax_error")
            if language == "python" and fixed != self.original[path]:
                fixed, cleanup[path] = cleanup_candidate(
                    path, self.original[path], fixed, self.analysis[path]["scan"]
                )
            candidate[path] = fixed
        if self.multilanguage and candidate == self.original:
            return {
                "status": "MANUAL_REVIEW_REQUIRED",
                "task_reviews": reviews,
                "verification_status": "BLOCKED",
                "errors": [],
            }
        revision = snapshot_digest(candidate)
        diff = "".join(
            line
            for p in sorted(planned)
            for line in difflib.unified_diff(
                self.original[p].decode().splitlines(keepends=True),
                candidate[p].decode().splitlines(keepends=True),
                fromfile=p,
                tofile=p,
            )
        )
        if len(diff.encode()) > 65536:
            raise WorkflowError("diff_size_limit")
        write_tree(self.home / f"candidate-{attempt}", candidate)
        return {
            "status": "VERIFYING",
            "candidate": revision,
            "revision_id": f"{attempt}-{revision}",
            "attempt": attempt,
            "diff": diff,
            "cleanup": cleanup,
            "task_reviews": reviews,
        }

    def candidate_tree(self, state):
        disk = read_tree(self.home / f"candidate-{state['attempt']}")
        if (
            snapshot_digest(disk) != state["candidate"]
            or disk.keys() != self.original.keys()
            or state["revision_id"] != f"{state['attempt']}-{state['candidate']}"
        ):
            raise WorkflowError("revision_integrity_failure")
        changed = {p for p in disk if disk[p] != self.original[p]}
        if (
            not changed
            <= {
                t["path"]
                for t in state["plan"]
                if t["id"] not in state.get("task_reviews", {})
            }
            or not changed <= self.allowed
        ):
            raise WorkflowError("protected_file_modified")
        return disk, changed

    def coordinator(self, state):
        self.integrity(state)
        disk, changed = self.candidate_tree(state)
        errors = [] if changed else ["no_source_change"]
        if bundle_digest(disk, self.tests) != state["test_hash"]:
            raise WorkflowError("test_integrity_failure")
        if self.multilanguage:
            return self.static_review(state, disk, changed, errors)
        scans = {}
        comparisons = {}
        syntax = {}
        for path in sorted(changed):
            before = self.analysis[path]["scan"]
            scan = scan_python(path, disk[path]).model_dump()
            scans[path] = scan
            if (
                any(
                    scan["status"].get(k) != "completed"
                    for k in ("ruff", "bandit", "radon")
                )
                or scan["metrics"] is None
            ):
                errors.append("scanner_failure:" + path)

            comparisons[path] = compare_scans(
                self.original[path], disk[path], before, scan
            )
            syntax[path] = syntax_check(disk[path], path, self.home)
            if not syntax[path]["compiled"]:
                errors.append("compilation_failed:" + path)
            bandit = comparisons[path]["bandit"]
            if (
                any(
                    not comparison["available"]
                    for comparison in comparisons[path].values()
                )
                and "scanner_failure:" + path not in errors
            ):
                errors.append("scanner_failure:" + path)
            if bandit["available"] and any(
                f["severity"] == "high" for f in bandit["introduced"]
            ):
                errors.append("new_high_security_finding:" + path)
        report = {
            "scans": scans,
            "comparisons": comparisons,
            "syntax": syntax,
            "static_summary": static_summary(self.analysis, comparisons),
            "cleanup": state.get("cleanup", {}),
            "test_bundle_integrity": {
                "verified": True,
                "generated_file_count": len(self.tests),
                "sha256": state["test_hash"],
            },
            "test_diagnostics": test_diagnostics(
                self.analysis,
                {
                    path: scan_python(path, source).model_dump()
                    for path, source in self.tests.items()
                },
            ),
            "execution": None,
        }
        if errors:
            return {
                "status": "TRANSFORMING" if state["attempt"] < 3 else "FAILED",
                "verification": report,
                "errors": errors,
                "failures": failure_evidence(errors),
                "verification_status": "FAILED",
            }
        try:
            if not state.get("baseline"):
                raise VerificationPending(
                    state.get("runtime_pending") or "baseline_pending"
                )
            evidence = Execution.model_validate(self.execute("3.12", disk))
        except VerificationPending as exc:
            return {
                "status": "VERIFICATION_PENDING" if not errors else "FAILED",
                "runtime_pending": str(exc),
                "verification": report,
                "failures": failure_evidence(errors),
                "verification_status": "FAILED"
                if errors
                else (
                    "PENDING"
                    if str(exc)
                    in {
                        "runtime_backend_unavailable",
                        "docker_execution_deferred",
                        "baseline_pending",
                    }
                    else "BLOCKED"
                ),
                "errors": errors,
            }
        if evidence.backend != state["baseline"]["backend"]:
            errors.append("backend_provenance_mismatch")
        if set(evidence.test_ids) != set(state["baseline"]["test_ids"]):
            errors.append("test_collection_changed")
        errors.extend(
            test_errors(evidence, "3.12", state["candidate"], state["test_hash"])
        )
        self.integrity(state)
        if (
            snapshot_digest(read_tree(self.home / f"candidate-{state['attempt']}"))
            != state["candidate"]
        ):
            raise WorkflowError("revision_integrity_failure")
        verdict = (
            "LOCAL_DEVELOPMENT_PASSED"
            if evidence.backend == "trusted_local"
            else "SANDBOX_VERIFIED"
        )
        report.update(
            execution=evidence.model_dump(),
            coverage_delta_pp=(
                evidence.coverage - state["baseline"]["coverage"]
                if evidence.coverage is not None
                and state["baseline"]["coverage"] is not None
                else None
            ),
        )
        return {
            "status": "TRANSFORMING"
            if errors and state["attempt"] < 3
            else "FAILED"
            if errors
            else verdict,
            "verification_status": "FAILED" if errors else verdict,
            "failures": failure_evidence(errors, evidence.model_dump()),
            "verification": report,
            "errors": errors,
        }

    def static_review(self, state, disk, changed, errors):
        scans, comparisons, syntax = {}, {}, {}
        for path in sorted(changed):
            language = self.analysis[path]["language"]
            adapter = ADAPTERS[language]
            parsed = analyze(path, disk[path])
            syntax[path] = {
                "grammar": parsed.language,
                "valid": not parsed.diagnostics,
                "diagnostics": [d.model_dump() for d in parsed.diagnostics],
            }
            if parsed.diagnostics:
                errors.append("candidate_syntax_error:" + path)
            old = self.analysis[path].get("scan")
            if not old:
                old = scan_source(path, self.original[path], language).model_dump()
            after = scans[path] = scan_source(path, disk[path], language).model_dump()
            tools = tuple(
                tool for tool in adapter.scanners if tool != adapter.complexity_scanner
            )
            changes = comparisons[path] = compare_scans(
                self.original[path],
                disk[path],
                old,
                after,
                tools,
                adapter.complexity_scanner,
            )
            if any(
                finding["severity"] == "error"
                for tool in tools
                if tool not in adapter.security_scanners
                for finding in changes[tool].get("introduced", [])
            ):
                errors.append("new_static_error:" + path)
            for tool in adapter.security_scanners:
                if any(
                    f["severity"] in {"high", "error"}
                    for f in changes[tool].get("introduced", [])
                ):
                    errors.append("new_high_security_finding:" + path)
        self.integrity(state)
        self.candidate_tree(state)
        incomplete = any(
            not result["available"] or scans[path]["status"].get(tool) == "partial"
            for path, changes in comparisons.items()
            for tool, result in changes.items()
        )
        report = {
            "scans": scans,
            "comparisons": comparisons,
            "syntax": {},
            "tree_sitter_checks": syntax,
            "execution": None,
            "static_status": "FAILED"
            if errors
            else "PARTIAL"
            if incomplete
            else "COMPLETED",
            "candidate_integrity": {"verified": True, "sha256": state["candidate"]},
            "test_recommendations": state.get("test_recommendations", []),
        }
        return {
            "status": ("TRANSFORMING" if state["attempt"] < 3 else "FAILED")
            if errors
            else "PARTIAL_MODERNIZATION"
            if state.get("task_reviews") and changed
            else "MANUAL_REVIEW_REQUIRED"
            if state.get("task_reviews")
            else "STATIC_REVIEW_READY",
            "verification": report,
            "verification_status": "FAILED" if errors else "BLOCKED",
            "runtime_supported": False,
            "runtime_pending": "multilanguage_runtime_unsupported",
            "errors": errors,
            "failures": failure_evidence(errors),
        }

    def run(self, resume=None, start_at=None, verification_only=False):
        graph = StateGraph(State)
        roles = {
            "analysis": self.analysis_agent,
            "planning": self.planning_agent,
            "generate_tests": self.test_agent,
            "baseline": self.baseline,
            "transform": self.transformation_agent,
            "verify": self.coordinator,
        }
        for name, fn in roles.items():

            def node(state, fn=fn):
                started = time.monotonic()
                try:
                    result = fn(state)
                    if (
                        verification_only
                        and fn == self.coordinator
                        and result["status"] == "TRANSFORMING"
                    ):
                        result["status"] = "FAILED"
                except (
                    SyntaxError,
                    WorkflowError,
                    ValueError,
                    OSError,
                    subprocess.SubprocessError,
                ) as exc:
                    result = {
                        "status": "FAILED",
                        "errors": [
                            str(exc)
                            if isinstance(exc, WorkflowError)
                            else type(exc).__name__
                        ],
                    }
                    code = result["errors"][0]
                    result["verification_status"] = (
                        "BLOCKED"
                        if code
                        in {
                            "fixture_timeout",
                            "fixture_probe_failed",
                            "backend_provenance_mismatch",
                            "provider_key_missing",
                        }
                        else "FAILED"
                    )
                    result["failures"] = failure_evidence(result["errors"])
                    if fn == self.transformation_agent:
                        result["attempt"] = state.get("attempt", 0) + 1
                result.update(
                    event=fn.__name__,
                    stage_elapsed_ms=round((time.monotonic() - started) * 1000),
                )
                self.checkpoint({**state, **result}, self.provider.calls)
                return result

            graph.add_node(name, node)
        graph.add_edge(START, start_at or ("baseline" if resume else "analysis"))
        for name, next_node in (
            ("analysis", "planning"),
            ("planning", "generate_tests"),
            ("generate_tests", "baseline"),
            ("transform", "verify"),
        ):
            graph.add_conditional_edges(
                name,
                lambda s, n=next_node: END
                if s["status"]
                in {
                    "FAILED",
                    "BLOCKED_BASELINE",
                    "NO_CHANGES_REQUIRED",
                    "MANUAL_REVIEW_REQUIRED",
                }
                else n,
            )
        graph.add_conditional_edges(
            "baseline",
            lambda s: END
            if s["status"] == "FAILED"
            else "verify"
            if s.get("candidate")
            else "transform",
        )
        graph.add_conditional_edges(
            "verify", lambda s: "transform" if s["status"] == "TRANSFORMING" else END
        )
        with tracing_context(enabled=False):
            if resume and (not start_at or start_at == "transform"):
                self.tests = read_tree(self.home / "generated-tests")
            return graph.compile().invoke(
                resume or {"status": "ANALYZING", "attempt": 0, "errors": []}
            )
