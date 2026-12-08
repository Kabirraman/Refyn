import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from git import Repo

from backend.refyn.intelligence import analyze
from backend.refyn.repository import AnalysisScope, ImportFailure, read_tree
from backend.refyn.static_tools import scan_source


class MultilanguageTests(unittest.TestCase):
    def test_reviewed_scanner_fixtures(self):
        fixtures = (
            (
                "python",
                "a.py",
                b"from typing import List\nx: List[int] = []",
                "ruff",
                "UP006",
            ),
            ("javascript", "a.js", b"var unused = 1;", "eslint", "no-var"),
            (
                "typescript",
                "a.tsx",
                b"const extra: number = 5; export const X=()=> <div/>;",
                "eslint",
                "@typescript-eslint/no-unused-vars",
            ),
            (
                "java",
                "A.java",
                b"class A { int f() { int count = 1; return 0; } }",
                "pmd",
                "UnusedLocalVariable",
            ),
            (
                "cpp",
                "a.cpp",
                b"int main() { int a[2]; return a[9]; }",
                "cppcheck",
                "arrayIndexOutOfBounds",
            ),
        )
        for language, path, blob, tool, rule in fixtures:
            with self.subTest(language=language):
                self.assertEqual(analyze(path, blob).language, language)
                result = scan_source(path, blob, language)
                if result.status.get(tool) == "unavailable":
                    self.skipTest(f"{tool} is unavailable")
                matches = [
                    f for f in result.findings if f.rule == rule and f.tool == tool
                ]
                self.assertTrue(matches, str(result.status))
                self.assertEqual(matches[0].language, language)
                self.assertGreater(matches[0].line, 0)
                if tool == "cppcheck":
                    self.assertEqual(result.status[tool], "partial")
                    self.assertNotIn("checkersReport", {f.rule for f in result.findings})

    def test_scanner_timeout_and_missing_tool(self):
        with patch("backend.refyn.static_tools.eslint"):
            with patch.dict(
                "backend.refyn.static_tools.TOOLS",
                {"eslint": self.fail_timeout, "semgrep": self.fail_unavailable},
            ):
                result = scan_source(
                    "file.js", b"function f(x){if(x)return 1;return 2;}", "javascript"
                )
        self.assertEqual(result.scanner_states["eslint"], "TIMEOUT")
        self.assertEqual(result.scanner_states["semgrep"], "UNAVAILABLE")
        self.assertEqual(result.metrics["blocks"][0]["complexity"], 2)

    @staticmethod
    def fail_timeout(*args):
        raise subprocess.TimeoutExpired("test", 1)

    @staticmethod
    def fail_unavailable(*args):
        raise FileNotFoundError

    def test_inventory_scoping_limits_and_ignores(self):
        with TemporaryDirectory() as folder, Repo.init(folder) as repo:
            root = Path(folder)
            files = {
                ".gitignore": "excluded.js\n",
                "src/keep.js": "const n = 1;\n",
                "src/main.py": "a = 1\nb = 2\n",
                "excluded.js": "var x = 1;\n",
                "library/min.min.js": "var a=1;\n",
                "vendor/dep.js": "var a=1;\n",
            }
            for path, text in files.items():
                file = root / path
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_text(text, encoding="utf8")
            repo.index.add(list(files))
            repo.index.commit("static analysis scope fixture")
            counts = {}
            scope = AnalysisScope(directories=["src"], languages=["javascript"])
            _, _, selected = read_tree(repo, 10000, 1, 5, scope=scope, counts=counts)
            self.assertEqual(list(selected), ["src/keep.js"])
            self.assertEqual(counts["eligible_files"], 2)
            self.assertEqual(counts["repository_files"], len(files))
            self.assertEqual(counts["indexed_lines"], 1)
            with self.assertRaisesRegex(ImportFailure, "2 files, limit 1"):
                read_tree(repo, 10000, 1, 5)
            scope = AnalysisScope(files=["src/main.py"])
            with self.assertRaisesRegex(ImportFailure, "2 lines, limit 1"):
                read_tree(repo, 10000, 10, 1, scope=scope)
