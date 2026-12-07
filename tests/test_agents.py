import tempfile
import unittest
from pathlib import Path

from backend.refyn.verification import bundle_digest
from backend.refyn.agents import Workflow
from backend.refyn.agent_contracts import Execution
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.intelligence import analyze
from backend.refyn.scanners import scan_python


class ScriptedGemini:
    calls = []

    def __init__(self):
        self.bad_path = None

    def ask(self, role, instruction, data, schema):
        if role == "analysis":
            ref = next(
                e
                for e in data["evidence"]
                if e["detail"].get("rule", "").startswith("UP")
            )
            self.ref = ref["id"]
            answer = {
                "items": [
                    dict(
                        path=data["path"],
                        line=ref["line"],
                        evidence_id=self.ref,
                        recommendation="Modernize type hints",
                    )
                ]
            }
        elif role == "planner":
            answer = {
                "tasks": [
                    dict(
                        id="annotations",
                        priority=1,
                        path="module.py",
                        references=[self.ref],
                        change="Modernize annotations",
                        risk="low",
                        dependencies=[],
                        testing=["Check result"],
                        strategy="contextual",
                    )
                ]
            }
        elif role == "test_engineer":
            bodies = {
                "unit": "assert head([2, 3]) == 2",
                "regression": "assert head([-1, 0]) == -1",
                "edge": "assert head([0]) == 0",
                "exception": "with pytest.raises(IndexError): head([])",
            }
            answer = {
                "cases": [
                    {
                        "kind": kind,
                        "source": f"import pytest\nfrom module import head\ndef test_{kind}():\n    {body}\n",
                    }
                    for kind, body in bodies.items()
                ]
            }
        else:
            assert "list[int]" in data["base"]
            answer = {
                "edits": [
                    dict(
                        path=self.bad_path or data["path"],
                        before="return x[0]",
                        after="return (x[0])",
                    )
                ]
            }
        return schema.model_validate(answer)


class TestRunner:
    backend = "docker"  # simulated sandbox receipts for workflow tests only

    def __init__(self, fail_until=0):
        self.attempt = 0
        self.fail_until = fail_until

    def execute(self, runtime, sources, generated_tests):
        if runtime == "3.12":
            self.attempt += 1
        fail = runtime == "3.12" and self.attempt <= self.fail_until
        return Execution(
            runtime=runtime,
            backend=self.backend,
            revision_hash=snapshot_digest(sources),
            bundle_hash=bundle_digest(sources, generated_tests),
            compiled=True,
            exit_code=int(fail),
            collected=4,
            test_ids=["unit", "regression", "boundary", "exception"],
            passed=4 - int(fail),
            failed=int(fail),
            errors=0,
            skipped=0,
            xfailed=0,
            xpassed=0,
            coverage=90.0,
            coverage_summary={
                "percent": 90.0,
                "num_statements": 10,
                "covered_lines": 9,
                "num_branches": 0,
                "covered_branches": 0,
            },
            duration_seconds=0.3,
            tool_versions={
                "pytest": "unit-double",
                "coverage": "unit-double",
                "pytest-cov": "unit-double",
            },
        )


class AgentWorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        source = b"from typing import List\ndef head(x: List[int]):\n    return x[0]\n"
        self.files = {
            "module.py": source,
            "client.js": b"let x = 1;",
            "assets/image.bin": bytes(range(100)),
            "tests/test_contract.py": b"def test_ok(): assert True",
        }
        parsed = analyze("module.py", source).model_dump()
        self.analysis = {
            "module.py": {
                "language": "python",
                "analysis": parsed,
                "scan": scan_python("module.py", source).model_dump(),
            }
        }
        self.checkpoints = []
        self.gemini = ScriptedGemini()

    def workflow(self, runner):
        return Workflow(
            self.gemini,
            lambda: dict(self.files),
            self.analysis,
            self.root,
            lambda state, calls: self.checkpoints.append(state.copy()),
            runner,
        )

    def test_five_roles_repair_and_preserve(self):
        original = snapshot_digest(self.files)
        state = self.workflow(TestRunner(1)).run()
        self.assertEqual(state["status"], "SANDBOX_VERIFIED")
        self.assertEqual(state["attempt"], 2)
        self.assertEqual(snapshot_digest(self.files), original)
        for path in ["client.js", "assets/image.bin", "tests/test_contract.py"]:
            self.assertEqual(
                (self.root / "candidate-2" / path).read_bytes(), self.files[path]
            )
        self.assertIn("list[int]", state["diff"])
        self.assertIn(
            "regression_failed",
            next(
                s["errors"]
                for s in self.checkpoints
                if "regression_failed" in s["errors"]
            ),
        )

    def test_new_high_finding_blocks_candidate_without_execution(self):
        from unittest.mock import patch
        from backend.refyn.agents import safe_fix

        def unsafe_candidate(source):
            return (
                safe_fix(source)
                + b"\nimport hashlib\ndef fingerprint(data): return hashlib.md5(data).digest()\n"
            )

        with patch("backend.refyn.agents.safe_fix", side_effect=unsafe_candidate):
            state = self.workflow(None).run()
        self.assertEqual(state["verification_status"], "FAILED")
        self.assertIn("new_high_security_finding:module.py", state["errors"])
        self.assertIsNone(state["verification"]["execution"])

    def test_repair_limit(self):
        result = self.workflow(TestRunner(9)).run()
        self.assertEqual((result["status"], result["attempt"]), ("FAILED", 3))

    def test_no_runner_generates_pending_static_candidate(self):
        state = self.workflow(None).run()
        self.assertEqual(state["status"], "VERIFICATION_PENDING")
        self.assertIsNone(state["verification"]["execution"])
        self.assertTrue((self.root / "candidate-1").exists())

    def test_patch_cannot_target_existing_tests(self):
        self.gemini.bad_path = "tests/test_contract.py"
        result = self.workflow(TestRunner()).run()
        self.assertIn("invalid_patch_target", result["errors"])

    def test_tampered_frozen_bundle_blocks(self):
        workflow = self.workflow(TestRunner())
        save = workflow.checkpoint

        def change(state, calls):
            save(state, calls)
            if state["status"] == "TRANSFORMING":
                next((self.root / "generated-tests").glob("*.py")).write_text("pass")

        workflow.checkpoint = change
        self.assertIn("test_integrity_failure", workflow.run()["errors"])

    def test_invalid_baseline_blocks_candidate(self):
        class BadBaseline(TestRunner):
            def execute(self, *args):
                receipt = super().execute(*args)
                return receipt.model_copy(
                    update={"collected": 0, "passed": 0, "test_ids": []}
                )

        result = self.workflow(BadBaseline()).run()
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("regression_failed", result["errors"])
        self.assertFalse((self.root / "candidate-1").exists())

    def test_false_references_and_forward_dependencies_rejected(self):
        original = self.gemini.ask

        def invalid_plan(role, *args):
            response = original(role, *args)
            if role == "planner":
                response.tasks[0].dependencies = ["future"]
            return response

        self.gemini.ask = invalid_plan
        result = self.workflow(TestRunner()).run()
        self.assertEqual(result["errors"], ["invalid_plan_reference"])

    def test_original_tampering_detected_before_candidate(self):
        workflow = self.workflow(TestRunner())
        callback = workflow.checkpoint

        def tamper(state, calls):
            callback(state, calls)
            if state["status"] == "TRANSFORMING":
                self.files["client.js"] = b"changed"

        workflow.checkpoint = tamper
        self.assertEqual(workflow.run()["errors"], ["original_integrity_failure"])

    def test_pending_resume_reuses_the_exact_candidate_and_bundle(self):
        pending = self.workflow(None).run()
        completed = self.workflow(TestRunner()).run(resume=pending)
        self.assertEqual(completed["status"], "SANDBOX_VERIFIED")
        self.assertEqual(completed["attempt"], 1)
        self.assertEqual(completed["candidate"], pending["candidate"])
        self.assertEqual(completed["test_hash"], pending["test_hash"])

    def test_valid_empty_analysis_is_terminal_without_candidate(self):
        source = b"def head(values: list[int]) -> int:\n    return values[0]\n"
        self.files["module.py"] = source
        record = self.analysis["module.py"]
        record["analysis"] = analyze("module.py", source).model_dump()
        record["scan"] = scan_python("module.py", source).model_dump()

        class NoChanges:
            calls = []

            def ask(inner, role, instruction, data, schema):
                self.assertEqual(role, "analysis")
                self.assertEqual(data["source"], source.decode())
                self.assertTrue(
                    any(
                        item["detail"].get("name") == "head"
                        for item in data["evidence"]
                    )
                )
                self.assertIn("security", instruction)
                return schema.model_validate({"items": []})

        self.gemini = NoChanges()
        state = self.workflow(None).run()
        self.assertEqual(state["status"], "NO_CHANGES_REQUIRED")
        self.assertEqual(state["analysis_summary"]["model_recommendations"], 0)
        self.assertEqual(
            [item["event"] for item in self.checkpoints], ["analysis_agent"]
        )
        self.assertFalse(list(self.root.iterdir()))

    def test_ruff_safe_findings_supply_a_plan_when_model_has_no_advice(self):
        class RuffOnly(ScriptedGemini):
            def ask(inner, role, instruction, data, schema):
                if role == "analysis":
                    self.assertTrue(
                        any(
                            item["detail"].get("rule", "").startswith("UP")
                            for item in data["evidence"]
                        )
                    )
                    return schema.model_validate({"items": []})
                self.assertEqual(role, "test_engineer")
                return super().ask(role, instruction, data, schema)

        self.gemini = RuffOnly()
        state = self.workflow(None).run()
        self.assertEqual(state["status"], "VERIFICATION_PENDING", state.get("errors"))
        self.assertTrue(state["analysis_summary"]["ruff_candidates_added"])
        self.assertTrue(
            all(item["source"] == "ruff" for item in state["recommendations"])
        )
        self.assertTrue(all(item["strategy"] == "ruff" for item in state["plan"]))
        self.assertIn("list[int]", state["diff"])

    def test_model_advice_and_ruff_share_one_recommendation_per_evidence(self):
        state = self.workflow(None).analysis_agent({})
        refs = [item["evidence_id"] for item in state["recommendations"]]
        self.assertEqual(len(set(refs)), len(refs))
        suggestions = [
            item
            for item in state["recommendations"]
            if item["evidence_id"] == self.gemini.ref
        ]
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["source"], "gemini")

    def test_malformed_advice_and_missing_context_remain_failures(self):
        class Malformed:
            calls = []

            def ask(inner, role, instruction, data, schema):
                return schema.model_validate({"items": None})

        self.gemini = Malformed()
        result = self.workflow(None).run()
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("ValidationError", result["errors"])

        self.analysis["module.py"]["analysis"].pop("python_ast")
        result = self.workflow(None).run()
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("missing_analysis_context", result["errors"])

    def test_cleanup_removes_patch_unused_import_without_extra_model_call(self):
        original = self.gemini.ask
        roles = []

        def introduce_unused_import(role, *args):
            roles.append(role)
            response = original(role, *args)
            if role == "transformer":
                response.edits[0].after = "import math\n    return (x[0])"
            return response

        self.gemini.ask = introduce_unused_import
        test_path = "tests/test_contract.py"
        self.analysis[test_path] = {
            "language": "python",
            "analysis": analyze(test_path, self.files[test_path]).model_dump(),
            "scan": scan_python(test_path, self.files[test_path]).model_dump(),
        }
        original_hash = snapshot_digest(self.files)
        result = self.workflow(None).run()
        self.assertEqual(result["status"], "VERIFICATION_PENDING", result.get("errors"))
        evidence = result["verification"]
        cleanup = evidence["cleanup"]["module.py"]
        self.assertIn(
            "F401", [finding["rule"] for finding in cleanup["introduced_by_patch"]]
        )
        self.assertIn(
            "F401", [finding["rule"] for finding in cleanup["resolved_by_cleanup"]]
        )
        self.assertNotIn(
            "F401",
            [
                finding["rule"]
                for finding in evidence["comparisons"]["module.py"]["ruff"][
                    "introduced"
                ]
            ],
        )
        self.assertNotIn("import math", result["diff"])
        self.assertEqual(roles.count("transformer"), 1)
        self.assertEqual(snapshot_digest(self.files), original_hash)
        self.assertEqual(
            (self.root / "candidate-1" / test_path).read_bytes(), self.files[test_path]
        )
        bundle = evidence["test_bundle_integrity"]
        self.assertTrue(bundle["verified"])
        self.assertEqual(bundle["generated_file_count"], 4)
        self.assertEqual(bundle["sha256"], result["test_hash"])
        self.assertTrue(evidence["test_diagnostics"]["existing"]["assertion_warnings"])
        self.assertTrue(evidence["test_diagnostics"]["generated"]["assertion_warnings"])
        self.assertIsNone(evidence["execution"])

    def test_cleanup_leaves_unselected_new_lint_visible(self):
        original = self.gemini.ask

        def introduce_unreviewed_fix(role, *args):
            response = original(role, *args)
            if role == "transformer":
                response.edits[0].after = "unused = 1\n    return (x[0])"
            return response

        self.gemini.ask = introduce_unreviewed_fix
        result = self.workflow(None).run()
        self.assertEqual(result["status"], "VERIFICATION_PENDING", result.get("errors"))
        findings = result["verification"]["comparisons"]["module.py"]["ruff"][
            "introduced"
        ]
        self.assertIn("F841", [finding["rule"] for finding in findings])
        self.assertGreaterEqual(
            result["verification"]["static_summary"]["introduced"], 1
        )
        self.assertIn("unused = 1", result["diff"])
