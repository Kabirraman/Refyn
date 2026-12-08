import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from git import Repo
from sqlalchemy import create_engine

from backend.refyn.api import create_app, metadata
from backend.refyn.intelligence import analyze
from backend.refyn.repository import ImportFailure, read_tree
from backend.refyn.scanners import scan_python
from backend.refyn.worker import process_one

FIXTURES = Path(__file__).parent / "fixtures" / "intelligence"


class GrammarTests(unittest.TestCase):
    def test_language_contracts(self):
        expected = {
            "store.py": (
                {"class:Store", "method:digest", "function:fetch"},
                {"hashlib", "typing"},
            ),
            "store.js": (
                {"class:Store", "method:run", "function:read"},
                {"tool", "reader"},
            ),
            "store.ts": (
                {"class:Store", "interface:RecordKey", "method:read", "function:run"},
                {"keys"},
            ),
            "view.tsx": ({"function:View"}, {"react"}),
            "Store.java": (
                {"class:Store", "constructor:Store", "method:count"},
                {"example", "java.util.List"},
            ),
            "store.cpp": (
                {"class:Store", "namespace:example", "method:count", "function:run"},
                {"vector"},
            ),
        }
        for filename, (symbols, dependencies) in expected.items():
            with self.subTest(filename=filename):
                source = (FIXTURES / filename).read_bytes()
                result = analyze(filename, source)
                self.assertTrue(result.tree)
                self.assertFalse(result.diagnostics)
                self.assertTrue(
                    symbols <= {f"{s.kind}:{s.name}" for s in result.symbols}
                )
                self.assertEqual(dependencies, {s.name for s in result.dependencies})
                for s in result.symbols:
                    self.assertIn(s.name, source[s.start_byte : s.end_byte].decode())
                if filename.endswith(".py"):
                    self.assertEqual(result.python_ast["async_functions"], ["fetch"])

    def test_all_grammars_report_malformed_source(self):
        for name in ("x.py", "x.js", "x.ts", "x.tsx", "X.java", "x.cpp"):
            with self.subTest(name=name):
                self.assertTrue(analyze(name, b"class {(").diagnostics)

    def test_utf16_editor_column(self):
        data = '"😀"; function f() {}'.encode()
        symbol = analyze("x.js", data).symbols[0]
        self.assertEqual(symbol.start_column, 7)
        self.assertEqual(symbol.start_byte, 8)

    def test_real_scanners_and_failed_scan(self):
        scan = scan_python("store.py", (FIXTURES / "store.py").read_bytes())
        self.assertEqual(set(scan.status.values()), {"completed"})
        self.assertTrue(any(f.rule.startswith("UP") for f in scan.findings))
        self.assertTrue(any(f.rule == "B324" for f in scan.findings))
        self.assertTrue(any(b["complexity"] > 1 for b in scan.metrics["blocks"]))
        self.assertIsInstance(scan.metrics["maintainability_index"], float)
        invalid = scan_python("broken.py", b"def (")
        self.assertTrue(invalid.status["bandit"].startswith("failed"))
        self.assertTrue(invalid.status["radon"].startswith("failed"))

    def test_repository_comments_cannot_hide_bandit_findings(self):
        source = b"import hashlib\nresult = hashlib.md5(b'fixture')  # nosec B324\n"
        scan = scan_python("subject.py", source)
        self.assertTrue(any(f.rule == "B324" for f in scan.findings))


class ImportPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_persisted_mixed_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            git_dir = folder / "fixture"
            repo = Repo.init(git_dir)
            self.addCleanup(repo.close)
            for p in FIXTURES.iterdir():
                if p.is_file():
                    (git_dir / p.name).write_bytes(p.read_bytes())
            (git_dir / "node_modules").mkdir()
            (git_dir / "node_modules" / "ignore.js").write_text("var x;")
            repo.index.add(
                [
                    str(p.relative_to(git_dir))
                    for p in git_dir.rglob("*")
                    if p.is_file() and ".git" not in p.parts
                ]
            )
            repo.index.commit("Curated code intelligence fixtures")
            for limits in [(1, 30, 3000), (100000, 1, 3000), (100000, 30, 1)]:
                with self.assertRaises(ImportFailure):
                    read_tree(repo, *limits)
            engine = create_engine("sqlite:///" + str(folder / "db"))
            metadata.create_all(engine)
            a, b = "a" * 32, "b" * 32
            app = create_app(
                engine, {hashlib.sha256(t.encode()).hexdigest(): t[0] for t in (a, b)}
            )
            try:
                env = {
                    "REFYN_APPROVED_REPOS": "fixture/mixed",
                    "WORKSPACE_ROOT": str(folder / "artifacts"),
                }
                with (
                    patch.dict(os.environ, env),
                    patch("backend.refyn.repository.clone", return_value=git_dir),
                ):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://test",
                        headers={"Authorization": "Bearer " + a},
                    ) as client:
                        body = {"repository_url": "https://github.com/fixture/mixed"}
                        response = await client.post("/api/v1/projects", json=body)
                        self.assertEqual(response.status_code, 202)
                        project, job = (
                            response.json()["project_id"],
                            response.json()["job_id"],
                        )
                        self.assertEqual(
                            (
                                await client.post("/api/v1/projects", json=body)
                            ).status_code,
                            429,
                        )
                        self.assertTrue(process_one(engine))
                        self.assertFalse(process_one(engine))
                        project_url = f"/api/v1/projects/{project}"
                        job_url = f"/api/v1/jobs/{job}"
                        self.assertEqual(
                            (await client.get(job_url)).json()["status"], "ANALYZED"
                        )
                        analysis = (await client.get(project_url + "/analysis")).json()
                        self.assertEqual(
                            analysis["snapshot"]["commit_sha"], repo.head.commit.hexsha
                        )
                        self.assertEqual(len(analysis["files"]), 6)
                        self.assertEqual(
                            len((await client.get(project_url + "/files")).json()), 6
                        )
                        for suffix in ("symbols", "dependencies"):
                            page = (
                                await client.get(
                                    project_url + "/" + suffix,
                                    params={"language": "java", "limit": 1},
                                )
                            ).json()
                            self.assertGreater(page["total"], 1)
                            self.assertEqual(len(page["items"]), 1)
                        findings = (await client.get(job_url + "/findings")).json()
                        self.assertIn("B324", {x["rule"] for x in findings["items"]})
                        for url in (
                            job_url,
                            job_url + "/findings",
                            project_url + "/files",
                            project_url + "/analysis",
                            project_url + "/symbols",
                            project_url + "/dependencies",
                        ):
                            self.assertEqual(
                                (
                                    await client.get(
                                        url, headers={"Authorization": "Bearer " + b}
                                    )
                                ).status_code,
                                404,
                            )
                        # API consent, durable claiming and a missing real provider key.
                        payload = {
                            "mode": "modernization",
                            "allow_provider_source": False,
                        }
                        self.assertEqual(
                            (
                                await client.post(project_url + "/runs", json=payload)
                            ).status_code,
                            422,
                        )
                        payload["allow_provider_source"] = True
                        self.assertEqual(
                            (
                                await client.post(
                                    project_url + "/runs",
                                    json=payload,
                                    headers={"Authorization": "Bearer " + b},
                                )
                            ).status_code,
                            404,
                        )
                        queued = await client.post(project_url + "/runs", json=payload)
                        self.assertEqual(queued.status_code, 202)
                        self.assertEqual(
                            (
                                await client.post(project_url + "/runs", json=payload)
                            ).status_code,
                            429,
                        )
                        agent_url = "/api/v1/jobs/" + queued.json()["job_id"]
                        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
                            self.assertTrue(process_one(engine))
                        evidence = (await client.get(agent_url + "/workflow")).json()
                        self.assertEqual(evidence["status"], "FAILED")
                        self.assertEqual(
                            evidence["checkpoints"][-1]["errors"],
                            ["provider_key_missing"],
                        )
                        self.assertEqual(
                            (
                                await client.get(
                                    agent_url + "/workflow",
                                    headers={"Authorization": "Bearer " + b},
                                )
                            ).status_code,
                            404,
                        )
                        self.assertEqual(
                            (await client.get(agent_url + "/export")).status_code, 409
                        )
                        files_url = project_url + "/files"
                        response = await client.get(
                            files_url, params={"path": "store.py"}
                        )
                        self.assertEqual(
                            response.json()["source"].encode(),
                            (FIXTURES / "store.py").read_bytes(),
                        )
                        (
                            folder / "artifacts" / project / response.json()["sha256"]
                        ).write_bytes(b"changed")
                        self.assertEqual(
                            (
                                await client.get(files_url, params={"path": "store.py"})
                            ).status_code,
                            409,
                        )
                        self.assertEqual(
                            (
                                await client.get(
                                    files_url, params={"path": "../escape"}
                                )
                            ).status_code,
                            422,
                        )
            finally:
                engine.dispose()
                repo.close()


class AdmissionTests(unittest.TestCase):
    def test_private_dns_is_rejected_before_spawning_git(self):
        from backend.refyn.repository import clone

        addresses = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with (
            patch.dict(os.environ, {"REFYN_APPROVED_REPOS": "fixture/mixed"}),
            patch("socket.getaddrinfo", return_value=addresses),
            patch("backend.refyn.repository.subprocess.Popen") as spawn,
        ):
            with self.assertRaisesRegex(ImportFailure, "unsafe_github_address"):
                clone("https://github.com/fixture/mixed", Path("."))
            spawn.assert_not_called()

    def test_git_tree_rejects_symlinks_even_in_filtered_directories(self):
        from git.index.typ import BaseIndexEntry
        from gitdb import IStream
        from io import BytesIO

        with tempfile.TemporaryDirectory() as folder, Repo.init(folder) as repo:
            data = b"ignored"
            blob = repo.odb.store(IStream("blob", len(data), BytesIO(data)))
            repo.index.add(
                [BaseIndexEntry((0o120000, blob.binsha, 0, "node_modules/link"))]
            )
            repo.index.commit("fixture with symlink metadata")
            with self.assertRaisesRegex(ValueError, "regular file"):
                read_tree(repo, 1024, 30, 3000)
