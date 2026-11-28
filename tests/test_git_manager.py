"""The Git manager: repository actions, history, branches and the dialog."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.git.repo_ops import (
    branches,
    checkout,
    commit,
    commit_diff,
    create_branch,
    discard,
    log_entries,
    repo_root,
    stage,
    unstage,
)
from nookfm.git.status import read_status

GIT = shutil.which("git")


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )


def make_repo() -> Path:
    root = Path(tempfile.mkdtemp(prefix="nookfm-gitmgr-"))
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "tester@example.com")
    _git(root, "config", "user.name", "Tester")
    (root / "readme.md").write_text("hello\n")
    _git(root, "add", "readme.md")
    _git(root, "commit", "-q", "-m", "first commit")
    return root


@unittest.skipUnless(GIT, "git is not installed")
class TestRepoOps(unittest.TestCase):
    def setUp(self) -> None:
        self.root = make_repo()

    def test_repo_root_from_subfolder(self) -> None:
        sub = self.root / "pkg"
        sub.mkdir()
        self.assertEqual(repo_root(sub), self.root)
        self.assertIsNone(repo_root(Path(tempfile.mkdtemp(prefix="nookfm-norepo-"))))

    def test_log_and_branches(self) -> None:
        history = log_entries(self.root, limit=5)
        self.assertEqual(len(history.commits), 1)
        self.assertEqual(history.commits[0].subject, "first commit")
        self.assertEqual(len(history.commits[0].short), 7)
        branch_list = branches(self.root)
        self.assertEqual([b.name for b in branch_list], ["main"])
        self.assertTrue(branch_list[0].current)

    def test_stage_commit_and_status(self) -> None:
        (self.root / "notes.txt").write_text("new\n")
        status = read_status(self.root)
        self.assertEqual(len(status.files), 1)
        entry = status.for_path(self.root / "notes.txt")
        self.assertEqual(entry.code, "?")
        self.assertTrue(stage(self.root, [self.root / "notes.txt"]).ok)
        self.assertTrue(read_status(self.root).for_path(self.root / "notes.txt").staged)
        self.assertTrue(unstage(self.root, [self.root / "notes.txt"]).ok)
        self.assertFalse(read_status(self.root).for_path(self.root / "notes.txt").staged)
        result = commit(self.root, "add notes", [self.root / "notes.txt"])
        self.assertTrue(result.ok, result.message)
        self.assertEqual(log_entries(self.root).commits[0].subject, "add notes")
        self.assertEqual(read_status(self.root).files, {})

    def test_commit_needs_a_message(self) -> None:
        (self.root / "a.txt").write_text("a\n")
        stage(self.root, [self.root / "a.txt"])
        result = commit(self.root, "   ")
        self.assertFalse(result.ok)
        self.assertIn("message", result.error.lower())

    def test_discard_restores_tracked_and_removes_untracked(self) -> None:
        (self.root / "readme.md").write_text("changed\n")
        (self.root / "junk.txt").write_text("junk\n")
        result = discard(self.root, [self.root / "readme.md", self.root / "junk.txt"])
        self.assertTrue(result.ok, result.message)
        self.assertEqual((self.root / "readme.md").read_text(), "hello\n")
        self.assertFalse((self.root / "junk.txt").exists())

    def test_branch_create_and_switch(self) -> None:
        self.assertTrue(create_branch(self.root, "feature/x").ok)
        self.assertEqual(read_status(self.root).branch, "feature/x")
        self.assertTrue(checkout(self.root, "main").ok)
        self.assertEqual(read_status(self.root).branch, "main")
        self.assertEqual(create_branch(self.root, "  ").ok, False)

    def test_commit_diff_shows_patch(self) -> None:
        (self.root / "readme.md").write_text("hello again\n")
        stage(self.root, [self.root / "readme.md"])
        commit(self.root, "second")
        sha = log_entries(self.root).commits[0].sha
        text = commit_diff(self.root, sha)
        self.assertIn("second", text)
        self.assertIn("+hello again", text)

    def test_ahead_count_from_upstream(self) -> None:
        remote = Path(tempfile.mkdtemp(prefix="nookfm-remote-")) / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=False)
        _git(self.root, "remote", "add", "origin", str(remote))
        _git(self.root, "push", "-q", "-u", "origin", "main")
        status = read_status(self.root)
        self.assertEqual(status.ahead, 0)
        (self.root / "readme.md").write_text("ahead\n")
        stage(self.root, [self.root / "readme.md"])
        commit(self.root, "ahead of origin")
        status = read_status(self.root)
        self.assertEqual(status.ahead, 1)
        self.assertIn("1 to push", status.tracking_note)


@unittest.skipUnless(GIT, "git is not installed")
class TestGitManagerDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-gitdlg-state-"))
        cls.core = NookCoreApp(base_dir_override=cls.tmp, load_plugins=False)
        cls.core.config.set("git.confirm_discard", False)

    def setUp(self) -> None:
        from nookfm.ui.dialogs.git_manager import GitManagerDialog

        self.root = make_repo()
        (self.root / "readme.md").write_text("edited\n")
        (self.root / "draft.txt").write_text("draft\n")
        self.dialog = GitManagerDialog(self.core, self.root)

    def tearDown(self) -> None:
        self.dialog.deleteLater()

    def test_header_and_change_rows(self) -> None:
        self.assertIn("main", self.dialog._header.text())
        self.assertEqual(self.dialog._changes.count(), 2)
        texts = [self.dialog._changes.item(i).text() for i in range(self.dialog._changes.count())]
        self.assertTrue(any("draft.txt" in t for t in texts))
        self.assertTrue(any("readme.md" in t for t in texts))

    def test_commit_button_follows_the_message(self) -> None:
        self.assertFalse(self.dialog._commit_btn.isEnabled())
        self.dialog._message.setPlainText("from the dialog")
        self.assertTrue(self.dialog._commit_btn.isEnabled())

    def test_commit_from_dialog_clears_changes(self) -> None:
        self.dialog._message.setPlainText("committed in the dialog")
        self.dialog.do_commit()
        status = read_status(self.root)
        self.assertEqual(status.files, {})
        self.assertIn("committed in the dialog", self.dialog._history.item(0).text())

    def test_stage_and_discard_buttons(self) -> None:
        self.dialog._changes.setCurrentRow(0)
        self.dialog.do_stage()
        staged = [f for f in read_status(self.root).files.values() if f.staged]
        self.assertEqual(len(staged), 1)
        self.dialog._changes.selectAll()
        self.dialog.do_discard()
        self.assertEqual(read_status(self.root).files, {})

    def test_history_pane_shows_a_patch(self) -> None:
        self.dialog._history.setCurrentRow(0)
        self.dialog.show_commit()
        self.assertIn("first commit", self.dialog._commit_view.toPlainText())

    def test_branch_tab_lists_and_creates(self) -> None:
        self.assertEqual(self.dialog._branches.count(), 1)
        self.dialog._new_branch.setText("topic")
        self.dialog.do_create_branch()
        self.assertEqual(read_status(self.root).branch, "topic")
        names = [self.dialog._branches.item(i).text() for i in range(self.dialog._branches.count())]
        self.assertTrue(any(n.startswith("topic") and "current" in n for n in names))

    def test_settings_defaults_and_page(self) -> None:
        from nookfm.core.config import default_config
        from nookfm.settings.pages.feature_pages import build_git_page
        from PySide6.QtWidgets import QCheckBox, QSpinBox

        git_defaults = default_config()["git"]
        for key in ("log_limit", "confirm_discard", "push_after_commit"):
            self.assertIn(key, git_defaults)
        self.assertIn("git_manager", default_config()["shortcuts"])
        page = build_git_page(self.core, None)
        self.assertTrue(page.findChildren(QCheckBox))
        spins = page.findChildren(QSpinBox)
        self.assertTrue(any(s.minimum() == 5 for s in spins))


if __name__ == "__main__":
    unittest.main()
