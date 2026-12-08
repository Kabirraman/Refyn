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
            candidate = read_tree(Path(directory) / "candidate-1")
            self.assertEqual(snapshot_digest(candidate), result["candidate"])
            self.assertEqual(
                candidate["tests/format.test.js"], SOURCES["tests/format.test.js"]
            )
            self.assertEqual(
                set(result["verification"]["tree_sitter_checks"]), set(EDITS)
            )
            self.assertEqual(len(result["test_recommendations"]), 5)
            self.assertEqual(read_tree(Path(directory) / "generated-tests"), {})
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
