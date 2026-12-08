from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from backend.refyn.agent_contracts import (
    Advice,
    Edit,
    Patch,
    Plan,
    Recommendations,
    Task,
)
from backend.refyn.agents import Workflow, read_tree
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.intelligence import analyze
from backend.refyn.scanners import scan_python


SOURCES = {
    "lib/sample.py": b"def f():\n    return 1\n",
    "lib/format.js": b"function format(x){return 'value: ' + x;}\n",
    "lib/format.ts": b"function format(x: string){return 'value: ' + x;}\n",
    "lib/Format.java": b"class Format { int value(){ return (1); } }\n",
    "lib/format.cpp": b"int value(){ return (1); }\n",
    "tests/format.test.js": b"function test(){return true;}\n",
}
EDITS = {
    "lib/sample.py": ("return 1", "return (1)"),
    "lib/format.js": ("'value: ' + x", '"value: " + x'),
    "lib/format.ts": ("'value: ' + x", '"value: " + x'),
    "lib/Format.java": ("return (1)", "return 1"),
    "lib/format.cpp": ("return (1)", "return 1"),
}


class ContractProvider:
    calls = []

    def __init__(self, empty=False, unauthorized=False):
        self.empty, self.unauthorized = empty, unauthorized

    def ask(self, role, prompt, data, schema):
        if role == "analysis":
            assert data["language"] and data["repository"]["scope"]
            e = data["evidence"][0]
            return Recommendations(
                items=[]
                if self.empty
                else [
                    Advice(
                        path=data["path"],
                        line=e["line"],
                        evidence_id=e["id"],
                        recommendation="Normalize the equivalent expression",
                    )
                ]
            )
        if role == "planner":
            return Plan(
                tasks=[
                    Task(
                        id=f"task{i}",
                        priority=1,
                        path=rec["path"],
                        references=[rec["evidence_id"]],
                        change="Replace expression",
                        rationale="Keep the same output",
                        expected_effect="Readable expression",
                        risk="low",
                        dependencies=[],
                        testing=["Check the original result."],
                        strategy="contextual",
                    )
                    for i, rec in enumerate(data["recommendations"])
                ]
            )
        if role == "transformer":
            path = data["path"]
            before, after = EDITS[path]
            return Patch(
                edits=[
                    Edit(
                        path="tests/format.test.js" if self.unauthorized else path,
                        before=before,
                        after=after,
                    )
                ]
            )
        raise AssertionError(role)


class MultilanguageWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analysis = {}
        for path, data in SOURCES.items():
            parsed = analyze(path, data)
            cls.analysis[path] = {
                "language": parsed.language,
                "analysis": parsed.model_dump(),
                "scan": scan_python(path, data).model_dump()
                if parsed.language == "python"
                else {"status": {}, "findings": [], "metrics": None},
            }

    def run_workflow(self, directory, provider, runner):
        return Workflow(
            provider,
            lambda: SOURCES,
            self.analysis,
            Path(directory),
            lambda *_: None,
            runner,
            multilanguage=True,
            repository={"scope": {"directories": ["lib"]}},
        ).run()

    def test_five_language_candidate_is_never_runtime_verified(self):
        runner = Mock()
        with TemporaryDirectory() as directory:
            result = self.run_workflow(directory, ContractProvider(), runner)
            self.assertEqual(
                result["status"], "STATIC_REVIEW_READY", result.get("errors")
            )
            self.assertFalse(result["runtime_supported"])
            candidate = read_tree(Path(directory).resolve() / "candidate-1")
            self.assertEqual(snapshot_digest(candidate), result["candidate"])
            self.assertEqual(
                candidate["tests/format.test.js"], SOURCES["tests/format.test.js"]
            )
            self.assertEqual(
                set(result["verification"]["tree_sitter_checks"]), set(EDITS)
            )
            self.assertEqual(len(result["test_recommendations"]), 5)
            self.assertEqual(
                read_tree(Path(directory).resolve() / "generated-tests"), {}
            )
            self.assertEqual(
                {t["language"] for t in result["plan"]},
                {"python", "javascript", "typescript", "java", "cpp"},
            )
        runner.execute.assert_not_called()

    def test_empty_recommendations_are_successful(self):
        with TemporaryDirectory() as directory:
            outcome = self.run_workflow(directory, ContractProvider(empty=True), Mock())
            self.assertEqual(outcome["status"], "NO_CHANGES_REQUIRED")

    def test_unauthorized_patch_is_rejected(self):
        with TemporaryDirectory() as directory:
            outcome = self.run_workflow(
                directory, ContractProvider(unauthorized=True), Mock()
            )
            self.assertEqual(outcome["errors"], ["invalid_patch_target"])
            self.assertFalse((Path(directory) / "candidate-1").exists())

    def test_task_risk_propagates_and_sensitive_files_stay_manual(self):
        workflow = object.__new__(Workflow)
        workflow.original = {
            "auth/login.js": b"export function login() {}",
            "lib/one.js": b"let one = 1;",
            "lib/two.js": b"let two = 2;",
            "lib/three.js": b"let three = 3;",
        }

        def task(id_, path, dependencies=(), references=()):
            return {
                "id": id_,
                "path": path,
                "risk": "low",
                "dependencies": dependencies,
                "references": references,
            }

        state = {
            "recommendations": [{"evidence_id": "e1", "risk": "high"}],
            "plan": [
                task("auth", "auth/login.js"),
                task("dependent", "lib/one.js", ["auth"]),
                task("same-file", "lib/one.js"),
                task("indirect", "lib/three.js", ["same-file"]),
                task("independent", "lib/two.js"),
                task("model-disagrees", "lib/one.js", references=["e1"]),
            ],
        }
        reviews = workflow.task_reviews(state)
        self.assertEqual(
            set(reviews),
            {"auth", "dependent", "model-disagrees", "same-file", "indirect"},
        )
        self.assertEqual(reviews["auth"]["risk"], "high")
        self.assertIn("prerequisite auth", reviews["dependent"]["reason"])
        self.assertEqual(reviews["model-disagrees"]["risk"], "high")

    def test_high_only_plan_ends_without_transformer_or_revision(self):
        class HighRiskProvider(ContractProvider):
            def ask(self, role, prompt, data, schema):
                if role == "transformer":
                    raise AssertionError(
                        "Manual tasks must never reach the transformer"
                    )
                result = super().ask(role, prompt, data, schema)
                if role == "planner":
                    for task in result.tasks:
                        task.risk = "high"
                return result

        with TemporaryDirectory() as directory:
            outcome = self.run_workflow(directory, HighRiskProvider(), Mock())
            self.assertEqual(outcome["status"], "MANUAL_REVIEW_REQUIRED")
            self.assertEqual(len(outcome["task_reviews"]), 5)
            self.assertFalse((Path(directory) / "candidate-1").exists())

    def test_mixed_risk_builds_only_independent_candidate_changes(self):
        class MixedRiskProvider(ContractProvider):
            def ask(self, role, prompt, data, schema):
                result = super().ask(role, prompt, data, schema)
                if role == "planner":
                    for task in result.tasks:
                        if task.path == "lib/format.js":
                            task.risk = "high"
                return result

        with TemporaryDirectory() as directory:
            outcome = self.run_workflow(directory, MixedRiskProvider(), Mock())
            self.assertEqual(outcome["status"], "PARTIAL_MODERNIZATION", outcome)
            self.assertEqual(outcome["verification_status"], "BLOCKED")
            candidate = read_tree(Path(directory).resolve() / "candidate-1")
            self.assertEqual(candidate["lib/format.js"], SOURCES["lib/format.js"])
            self.assertNotEqual(candidate["lib/format.ts"], SOURCES["lib/format.ts"])
            self.assertEqual(snapshot_digest(candidate), outcome["candidate"])

    def test_overlapping_patch_cannot_create_a_revision(self):
        class OverlapProvider(ContractProvider):
            def ask(self, role, prompt, data, schema):
                if role == "transformer":
                    path = data["path"]
                    return Patch(
                        edits=[
                            Edit(path=path, before="return (1)", after="return 1"),
                            Edit(path=path, before="(1)", after="2"),
                        ]
                    )
                return super().ask(role, prompt, data, schema)

        with TemporaryDirectory() as directory:
            outcome = self.run_workflow(directory, OverlapProvider(), Mock())
            self.assertEqual(outcome["errors"], ["overlapping_patch_edits"])
            self.assertFalse((Path(directory) / "candidate-1").exists())

    def test_new_eslint_error_blocks_candidate(self):
        from backend.refyn.static_tools import scan_source

        path = "lib/format.js"
        original = {path: SOURCES[path]}
        parsed = analyze(path, original[path])
        baseline = scan_source(path, original[path], "javascript")
        if baseline.status.get("eslint") != "completed":
            self.skipTest("ESLint is unavailable")

        class UnreachableCodeProvider(ContractProvider):
            def ask(self, role, prompt, data, schema):
                if role == "transformer":
                    return Patch(
                        edits=[
                            Edit(
                                path=path,
                                before="return 'value: ' + x;",
                                after="return 'value: ' + x; x++;",
                            ),
                        ]
                    )
                return super().ask(role, prompt, data, schema)

        with TemporaryDirectory() as directory:
            result = Workflow(
                UnreachableCodeProvider(),
                lambda: original,
                {
                    path: {
                        "language": "javascript",
                        "analysis": parsed.model_dump(),
                        "scan": baseline.model_dump(),
                    }
                },
                Path(directory),
                lambda *_: None,
                multilanguage=True,
                repository={"scope": {"directories": ["lib"]}},
            ).run(verification_only=True)
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("new_static_error:" + path, result["errors"])
        self.assertIn(
            "no-unreachable",
            {
                finding["rule"]
                for finding in result["verification"]["comparisons"][path]["eslint"][
                    "introduced"
                ]
            },
        )
