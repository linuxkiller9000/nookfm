"""Tests for git status badges and per-file diffs."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.git.status import (
    GitStatusService,
    diff_text,
    find_repo_root,
    git_available,
    read_status,
)


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(root),
        },
    )


@unittest.skipUnless(git_available(), "git is not installed")
class TestRepoStatus(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "kept.txt").write_text("one\n")
        git(self.root, "add", "kept.txt")
        git(self.root, "commit", "-q", "-m", "first")
        (self.root / "kept.txt").write_text("one\ntwo\n")
        (self.root / "fresh.txt").write_text("hello\n")
        (self.root / "staged.txt").write_text("staged\n")
        git(self.root, "add", "staged.txt")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_finds_the_repository_root_from_a_subfolder(self) -> None:
        sub = self.root / "sub"
        sub.mkdir()
        self.assertEqual(find_repo_root(sub), self.root)
        self.assertEqual(find_repo_root(self.root / "kept.txt"), self.root)

    def test_status_marks_modified_untracked_and_staged(self) -> None:
        status = read_status(self.root)
        self.assertTrue(status.is_repo)
        self.assertEqual(status.branch, "main")
        self.assertEqual(status.for_path(self.root / "kept.txt").code, "M")
        self.assertEqual(status.for_path(self.root / "fresh.txt").code, "?")
        self.assertEqual(status.for_path(self.root / "fresh.txt").label, "untracked")
        staged = status.for_path(self.root / "staged.txt")
        self.assertEqual(staged.code, "A")
        self.assertTrue(staged.staged)
        self.assertIn("modified", status.summary())
        self.assertIn("main", status.summary())

    def test_status_is_graceful_outside_a_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp)
            status = read_status(plain)
            self.assertFalse(status.is_repo)
            self.assertEqual(status.summary(), "")
            self.assertTrue(status.error)

    def test_diff_shows_the_changed_lines(self) -> None:
        text = diff_text(self.root, self.root / "kept.txt")
        self.assertIn("+two", text)
        self.assertIn("kept.txt", text)

    def test_diff_of_untracked_file_shows_its_contents(self) -> None:
        text = diff_text(self.root, self.root / "fresh.txt")
        self.assertIn("new file: fresh.txt", text)
        self.assertIn("+hello", text)

    def test_diff_of_unchanged_file_says_so(self) -> None:
        git(self.root, "commit", "-qam", "second")
        text = diff_text(self.root, self.root / "kept.txt")
        self.assertIn("No changes", text)

    def test_async_service_returns_the_same_status(self) -> None:
        service = GitStatusService()
        try:
            future = service.status_async(self.root)
            status = future.result(timeout=10)
            self.assertEqual(status.branch, "main")
            self.assertIsNotNone(service.cached(self.root))
            diff = service.diff_async(self.root, self.root / "kept.txt").result(timeout=10)
            self.assertIn("+two", diff)
        finally:
            service.shutdown()
