import ast
import hashlib
import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "benchmarks"


class BenchmarkEvidenceTests(unittest.TestCase):
    def test_corpus_and_evidence(self):
        rows = json.loads((ROOT / "results/raw.json").read_text(encoding="utf8"))[
            "rows"
        ]
        fixtures = list((ROOT / "fixtures").iterdir())
        self.assertTrue(20 <= len(fixtures) <= 30)
        self.assertEqual(len(rows), 3 * len(fixtures))
        for fixture in fixtures:
            case = [r for r in rows if r["fixture"] == fixture.name]
            self.assertEqual(
                {r["arm"] for r in case}, {"ruff", "direct_llm", "refyn_hybrid"}
            )
            for file in fixture.glob("*.py"):
                ast.parse(file.read_text(encoding="utf8"))
                expected = hashlib.sha256(file.read_bytes()).hexdigest()
                for row in case:
                    self.assertEqual(
                        row["source_sha256"]
                        if file.name == "subject.py"
                        else row["tests"][file.name],
                        expected,
                    )
            for row in case:
                if row["status"] in {"not_executed", "static_only"}:
                    self.assertIsNone(row["verified"])
                    self.assertIsNone(row["heldout_failures"])
                    self.assertIsNone(row["coverage_change_pp"])
                if row["status"] == "not_executed":
                    self.assertIsNone(row["tokens"])

    def test_hybrid_uses_production_graph_without_runtime(self):
        from benchmarks.run import hybrid
        from tests.test_agents import ScriptedGemini

        class Provider(ScriptedGemini):
            calls = []

            def ask(self, role, instruction, data, schema):
                response = super().ask(role, instruction, data, schema)
                if role == "planner":
                    response.tasks[0].path = "subject.py"
                self.calls.append({"tokens": 1})
                return response

        source = b"from typing import List\ndef head(x: List[int]):\n    return x[0]\n"
        metrics = {}
        with TemporaryDirectory() as directory:
            candidate = hybrid(source, Path(directory), Provider(), metrics)
        self.assertIn(b"list[int]", candidate)
        self.assertEqual(metrics["workflow_status"], "VERIFICATION_PENDING")
        self.assertEqual(metrics["provider_calls"], 4)
        self.assertEqual(metrics["tokens"], 4)

    def test_validated_cache_replay_spends_no_new_request_budget(self):
        from benchmarks.provider import (
            BenchmarkProvider,
            DirectCandidate,
            RequestBudget,
        )
        from backend.refyn.gemini import WorkflowError

        class Client:
            def __init__(self, model):
                self.calls = []

            def ask(self, *args):
                self.calls.append({"tokens": 14})
                return DirectCandidate(source="value = 1\n")

        with (
            TemporaryDirectory() as directory,
            patch("benchmarks.provider.Gemini", Client),
        ):
            args = ("direct", "instruction", {"source": "value=1"}, DirectCandidate)
            fresh = BenchmarkProvider("gemini-test", RequestBudget(1), Path(directory))
            self.assertEqual(fresh.ask(*args).source, "value = 1\n")
            self.assertEqual(fresh.budget.remaining, 0)
            replay = BenchmarkProvider("gemini-test", RequestBudget(0), Path(directory))
            self.assertEqual(replay.ask(*args).source, "value = 1\n")
            self.assertTrue(replay.calls[0]["cached"])
            with self.assertRaisesRegex(WorkflowError, "budget_exhausted"):
                replay.ask("direct", "different instructions", args[2], DirectCandidate)
            next(Path(directory).glob("*.json")).write_text("{}", encoding="utf8")
            with self.assertRaisesRegex(WorkflowError, "budget_exhausted"):
                replay.ask(*args)

    def test_heldout_failure_blocks_verification_without_triggering_repair(self):
        from benchmarks.run import digest, evaluate_candidate

        fixture = ROOT / "fixtures" / "list-type"
        original = (fixture / "subject.py").read_bytes()
        clean = dict(
            compiled=True,
            exit_code=0,
            passed=1,
            collected=1,
            skipped=0,
            failed=0,
            test_ids=["test"],
            coverage={"percent_covered": 100},
        )
        failure = dict(clean, passed=0, failed=1, exit_code=1)
        scan = dict(ruff=[], bandit=[], complexity=[], maintainability=100)
        row = dict(
            baseline_scan=scan,
            baseline={"regression": clean, "heldout": clean},
            tests={p.name: digest(p.read_bytes()) for p in fixture.glob("test_*.py")},
        )
        with TemporaryDirectory() as directory:
            case = Path(directory)
            (case / "subject.py").write_bytes(
                original.replace(b"List[int]", b"list[int]")
            )
            with (
                patch("benchmarks.run.evaluate", side_effect=[clean, failure]),
                patch("benchmarks.run.scan", return_value=scan),
            ):
                self.assertFalse(
                    evaluate_candidate(
                        case,
                        fixture,
                        row,
                        original,
                        {"3.10": "baseline", "3.12": "target"},
                        None,
                    )
                )
        self.assertIs(row["verified"], False)
        self.assertEqual(row["heldout_failures"], 1)
        self.assertEqual(row["regression_pass_rate"], 1)

    def test_review_draft_does_not_authorize_execution(self):
        from benchmarks.review_draft import records

        records_ = records(json.loads((ROOT / "results/raw.json").read_bytes()))
        self.assertGreaterEqual(len(records_), 44)
        self.assertTrue(all(not item["manually_reviewed"] for item in records_))
