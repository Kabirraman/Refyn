import unittest

from backend.refyn.ingestion import approved_url, relative_path, snapshot_digest


class IngestionTests(unittest.TestCase):
    def test_allowlist(self):
        approved = {"Team/Example"}
        self.assertEqual(approved_url("https://github.com/team/example", approved),
                         "https://github.com/team/example.git")
        for url in ["http://github.com/team/example", "https://github.com/team/other",
                    "https://github.com@elsewhere/team/example", "https://github.com/team/example?x"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                approved_url(url, approved)

    def test_paths(self):
        self.assertEqual(relative_path("src/main.py"), "src/main.py")
        for path in ["../x", "/tmp", "src/.git/config", "C:/x", "a//b", "CON.py", "x:stream"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                relative_path(path)

    def test_hash_binds_names_and_bytes(self):
        files = {"a": b"one", "b": b"two"}
        self.assertEqual(snapshot_digest(files), snapshot_digest(dict(reversed(files.items()))))
        for change in [{"a": b"two", "b": b"one"}, {"a": b"one", "c": b"two"}]:
            self.assertNotEqual(snapshot_digest(files), snapshot_digest(change))
    def test_snapshot_rejects_ambiguous_trees(self):
        for names in [("SRC/a", "src/b"), ("a", "a/b"), ("a", "A")]:
            with self.subTest(names=names), self.assertRaises(ValueError):
                snapshot_digest(dict.fromkeys(names, b"source"))
    def test_path_limits(self):
        for path in ["x/" * 64 + "a", "é" * 128, "x/" * 2048]:
            with self.assertRaises(ValueError):
                relative_path(path)
    def test_git_entry_admission(self):
        from backend.refyn.ingestion import repository_blob
        self.assertEqual(repository_blob("src/main.py", "100644"), "src/main.py")
        for path, mode in [("link", "120000"), ("module", "160000"), ("tree", "040000"),
                           (".gitmodules", "100644"), ("../entry", "100755")]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                repository_blob(path, mode)
