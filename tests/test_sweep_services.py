"""Service sweep: git status, hashing, archives and the search engine."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.core.application import NookCoreApp
from nookfm.git import status as git_status


def have(binary: str) -> bool:
    from shutil import which

    return which(binary) is not None


class ServiceSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(tempfile.mkdtemp(prefix="nookfm-sweep-"))
        cls.core = NookCoreApp(base_dir_override=cls.base / "state", load_plugins=False)

    # --- git --------------------------------------------------------------
    @unittest.skipUnless(have("git"), "git not installed")
    def test_git_status_reports_modified_staged_and_untracked(self) -> None:
        repo = Path(tempfile.mkdtemp(prefix="repo-", dir=self.base))
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"}
        def git(*args: str) -> None:
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)
        git("init", "-q")
        (repo / "kept.txt").write_text("one", encoding="utf-8")
        (repo / "changed.txt").write_text("before", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "init")
        (repo / "changed.txt").write_text("after", encoding="utf-8")
        (repo / "staged.txt").write_text("new", encoding="utf-8")
        git("add", "staged.txt")
        (repo / "untracked.txt").write_text("loose", encoding="utf-8")

        status = git_status.read_status(repo)
        self.assertTrue(status.is_repo)
        self.assertIsNotNone(status.for_path(repo / "changed.txt"))
        self.assertIsNotNone(status.for_path(repo / "staged.txt"))
        self.assertIsNotNone(status.for_path(repo / "untracked.txt"))
        self.assertIsNone(status.for_path(repo / "kept.txt"), "a clean file should carry no mark")

    def test_non_repo_reports_cleanly(self) -> None:
        plain = Path(tempfile.mkdtemp(prefix="plain-", dir=self.base))
        status = git_status.read_status(plain)
        self.assertFalse(status.is_repo)

    # --- hashing ----------------------------------------------------------
    def test_hashes_match_known_values(self) -> None:
        target = Path(tempfile.mkdtemp(prefix="hash-", dir=self.base)) / "x.txt"
        target.write_text("abc", encoding="utf-8")
        digests = self.core.operations.compute_hashes(target, algorithms=["md5", "sha256"])
        self.assertEqual(digests.get("md5"), "900150983cd24fb0d6963f7d28e17f72")
        self.assertEqual(
            digests.get("sha256"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

    # --- archives ---------------------------------------------------------
    @unittest.skipUnless(have("zip") and have("unzip"), "zip tooling not installed")
    def test_zip_round_trip_keeps_content(self) -> None:
        work = Path(tempfile.mkdtemp(prefix="zip-", dir=self.base))
        src = work / "inside.txt"
        src.write_text("payload", encoding="utf-8")
        archive = work / "pack.zip"
        subprocess.run(["zip", "-q", str(archive), src.name], cwd=work, check=True, capture_output=True)
        out = work / "unpacked"
        out.mkdir()
        subprocess.run(["unzip", "-q", str(archive), "-d", str(out)], check=True, capture_output=True)
        self.assertEqual((out / "inside.txt").read_text(encoding="utf-8"), "payload")

    # --- search -----------------------------------------------------------
    @unittest.skipUnless(have("fd"), "fd not installed")
    def test_search_finds_a_file_in_a_deep_tree(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="deep-", dir=self.base))
        deep = root / "a" / "b" / "c" / "d"
        deep.mkdir(parents=True)
        target = deep / "needle-2024.txt"
        target.write_text("x", encoding="utf-8")
        from nookfm.search.filters import SearchQuery

        report = self.core.search.execute(SearchQuery(text="needle-2024", root_dir=root, max_results=20))
        paths = [Path(hit.path) for hit in report.hits]
        self.assertIn(target, paths, f"search backend used: {report.backend_used}")
