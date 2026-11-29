"""Tests for git status badges and per-file diffs."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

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


class TestGitBadgesInTheWindow(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _pump(self, predicate, timeout: float = 10.0) -> bool:
        import time as _t

        deadline = _t.time() + timeout
        while _t.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            _t.sleep(0.02)
        return predicate()

    def test_status_bar_and_badges(self) -> None:
        from nookfm.core.application import NookCoreApp
        from nookfm.ui.main_window import MainWindow

        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "tracked.py").write_text("a\n")
        git(self.repo, "add", "tracked.py")
        git(self.repo, "commit", "-q", "-m", "one")
        (self.repo / "tracked.py").write_text("a\nb\n")
        (self.repo / "fresh.py").write_text("c\n")

        core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        win = MainWindow(core, start_path=self.repo)
        try:
            win.show()
            ok = self._pump(lambda: "main" in win._status_right.text())
            self.assertTrue(ok, f"status bar never showed the branch: {win._status_right.text()!r}")
            self.assertIn("modified", win._status_right.text())
            model = win.file_area().model
            rows = {model.entry_at(r).name: r for r in range(model.rowCount())}
            self.assertEqual(model.data(model.index(rows["tracked.py"], model.GIT_COLUMN)), "M")
            self.assertEqual(model.data(model.index(rows["fresh.py"], model.GIT_COLUMN)), "?")
            tooltip = model.data(model.index(rows["fresh.py"], model.GIT_COLUMN), 3)
            self.assertIn("untracked", tooltip)
        finally:
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_plain_folder_shows_no_badges(self) -> None:
        from nookfm.core.application import NookCoreApp
        from nookfm.ui.main_window import MainWindow

        plain = self.root / "plain"
        plain.mkdir()
        (plain / "note.txt").write_text("x")
        core = NookCoreApp(base_dir_override=self.root / "state2", load_plugins=False)
        win = MainWindow(core, start_path=plain)
        try:
            win.show()
            self._pump(lambda: "Free space" in win._status_right.text())
            self.assertNotIn("main", win._status_right.text())
            model = win.file_area().model
            self.assertEqual(model.data(model.index(0, model.GIT_COLUMN)), "")
        finally:
            win.close()
            win.deleteLater()
            self.app.processEvents()


class TestDiffDialogHtml(unittest.TestCase):
    def test_diff_lines_are_coloured(self) -> None:
        from nookfm.ui.dialogs.diff import diff_to_html

        html = diff_to_html("@@ -1 +1 @@\n-old line\n+new line\n context\n")
        self.assertIn("color:#4ade80", html)
        self.assertIn("color:#f87171", html)
        self.assertIn("color:#7dd3fc", html)
        self.assertIn("+new line", html)
        self.assertIn("-old line", html)

    def test_diff_escapes_markup(self) -> None:
        from nookfm.ui.dialogs.diff import diff_to_html

        html = diff_to_html("+<script>alert(1)</script>\n")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)


class TestGitSettings(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])

    def test_git_settings_exist_and_apply(self) -> None:
        from nookfm.core.config import default_config
        from nookfm.core.application import NookCoreApp
        from nookfm.ui.main_window import MainWindow

        defaults = default_config()["git"]
        self.assertEqual(
            defaults,
            {
                "show_badges": True,
                "show_branch": True,
                "diff_in_panel": True,
                "diff_context": 3,
                "log_limit": 50,
                "confirm_discard": True,
                "push_after_commit": False,
                "clone_dir": "",
                "known_repos": [],
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            (repo / "a.txt").write_text("x\n")
            core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
            core.config.set("git.show_badges", False)
            core.config.set("git.show_branch", False)
            core.config.set("git.diff_in_panel", False)
            win = MainWindow(core, start_path=repo)
            try:
                win.show()
                import time as _t

                deadline = _t.time() + 8
                while _t.time() < deadline:
                    self.app.processEvents()
                    _t.sleep(0.02)
                    if win._git_status is not None:
                        break
                self.assertIsNotNone(win._git_status)
                self.assertEqual(win._git_status.branch, "main")
                # The branch line is switched off, so the status bar stays quiet.
                self.assertNotIn("main", win._status_right.text())
                model = win.file_area().model
                self.assertEqual(model.data(model.index(0, model.GIT_COLUMN)), "")
                labels = [win.inspector.tabs.tabText(i) for i in range(win.inspector.tabs.count())]
                self.assertNotIn("Changes", labels)
            finally:
                win.close()
                win.deleteLater()
                self.app.processEvents()
