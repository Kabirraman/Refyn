"""Static fixture checks and receipt validation. No subject modules are imported."""

import unittest
from pathlib import Path

from backend.refyn._coverage_report import parse_coverage
from backend.refyn.scanners import scan_python
from backend.refyn.verification import bundle_manifest, compare_scans, syntax_check


class VerificationEvidenceTests(unittest.TestCase):
    def test_ast_and_bytecode_are_distinct_gates(self):
        self.assertFalse(syntax_check(b"def (", "broken.py")["ast"])
        result = syntax_check(b"return 1", "module.py")
        self.assertTrue(result["ast"])
        self.assertFalse(result["compiled"])
        self.assertTrue(
            syntax_check(b"raise AssertionError()", "static.py")["compiled"]
        )

    def test_curated_before_after_and_new_security_finding(self):
        fixtures = Path(__file__).parent / "fixtures" / "verification"
        legacy = (fixtures / "legacy.py").read_bytes()
        modern = (fixtures / "modern.py").read_bytes()
        insecure = (
            modern
            + b"\nimport hashlib\ndef fingerprint(data): return hashlib.md5(data).digest()\n"
        )

        def scan(source):
            return scan_python("module.py", source).model_dump()

        baseline = scan(legacy)
        comparison = compare_scans(legacy, modern, baseline, scan(modern))
        self.assertTrue(comparison["ruff"]["resolved"])
        self.assertTrue(comparison["radon"]["available"])
        self.assertEqual(comparison["bandit"]["introduced"], [])
        security = compare_scans(legacy, insecure, baseline, scan(insecure))["bandit"]
        self.assertIn(
            ("B324", "high"),
            [(f["rule"], f["severity"]) for f in security["introduced"]],
        )

    def test_frozen_bundle_binds_test_helpers_and_policy(self):
        source = {"tests/helper.py": b"a=1", "test_old.py": b"pass"}
        generated = {"test_old.py": b"pass"}
        original = bundle_manifest(source, generated)
        self.assertEqual(original["existing_test_files"], ["test_old.py"])
        self.assertIn("generated/test_old.py", original["files"])
        source["tests/helper.py"] = b"a=2"
        self.assertNotEqual(
            bundle_manifest(source, generated)["sha256"], original["sha256"]
        )

    def test_coverage_counts_and_missing_denominators(self):
        totals = {
            "num_statements": 2,
            "covered_lines": 2,
            "num_branches": 2,
            "covered_branches": 1,
            "percent_covered": 75,
        }

        def parse(**changes):
            return parse_coverage(
                {"meta": {"branch_coverage": True}, "totals": dict(totals, **changes)}
            )

        self.assertEqual(parse()["branch_percent"], 50)
        self.assertIsNone(
            parse(num_branches=0, covered_branches=0, percent_covered=100)[
                "branch_percent"
            ]
        )
        for changes in (
            {"percent_covered": 100},
            {"covered_lines": 3},
            {"num_branches": -1},
        ):
            with self.assertRaises(ValueError):
                parse(**changes)

    def test_unchanged_eslint_binding_and_legacy_cppcheck_note(self):
        warning = dict(
            tool="eslint",
            rule="no-unused-vars",
            path="sample.js",
            line=1,
            column=10,
            severity="warning",
            message="Unused f",
        )
        note = dict(
            tool="cppcheck",
            rule="checkersReport",
            path="sample.cpp",
            line=1,
            severity="information",
            message="Active checkers: 12/34",
        )
        style = dict(
            tool="cppcheck",
            rule="constVariable",
            path="sample.cpp",
            line=1,
            column=14,
            severity="style",
            message="Array a can be const",
        )
        status = {"eslint": "completed", "cppcheck": "partial"}
        delta = compare_scans(
            b"function f(){ var x=1; return x; }",
            b"function f(){ const x=1; return x; }",
            {"status": status, "findings": [warning, style, note]},
            {"status": status, "findings": [warning, style]},
            ("eslint", "cppcheck"),
        )
        self.assertEqual(delta["eslint"]["remaining"], 1)
        self.assertFalse(delta["eslint"]["resolved"])
        self.assertFalse(delta["eslint"]["introduced"])
        self.assertFalse(delta["cppcheck"]["resolved"])
        self.assertFalse(delta["cppcheck"]["introduced"])
        self.assertEqual(delta["cppcheck"]["remaining"], 1)
