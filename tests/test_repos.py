"""The repository list: discovery, remembering, cloning with existing keys."""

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
from nookfm.core.config import default_config
from nookfm.git.repos import (
    clone,
    clone_dir,
    describe,
    discover,
    forget,
    known_roots,
    remember,
)

GIT = shutil.which("git")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)


def make_repo(parent: Path, name: str) -> Path:
    root = parent / name
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "T")
    (root / "README.md").write_text("hi\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    return root


@unittest.skipUnless(GIT, "git is not installed")
class TestDiscovery(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-repos-"))
        self.one = make_repo(self.base, "alpha")
        self.two = make_repo(self.base, "beta")
        (self.two / "changed.txt").write_text("x\n")
        self.plain = self.base / "not-a-repo"
        self.plain.mkdir()

    def test_discover_finds_repos_and_skips_plain_folders(self) -> None:
        entries = discover([self.base])
        names = [e.name for e in entries]
        self.assertEqual(names, ["alpha", "beta"])
        beta = next(e for e in entries if e.name == "beta")
        self.assertEqual(beta.branch, "main")
        self.assertEqual(beta.changes, 1)

    def test_describe_from_a_subfolder(self) -> None:
        sub = self.one / "src"
        sub.mkdir()
        entry = describe(sub)
        self.assertEqual(entry.root, self.one)
        self.assertIn("alpha", entry.line)
        self.assertIn("main", entry.line)

    def test_not_a_repo_is_none(self) -> None:
        self.assertIsNone(describe(self.plain))

    def test_remember_and_forget(self) -> None:
        core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        remember(core.config, self.one)
        remember(core.config, self.one)
        self.assertEqual(known_roots(core.config), [self.one])
        forget(core.config, self.one)
        self.assertEqual(known_roots(core.config), [])

    def test_clone_into_a_folder(self) -> None:
        dest = self.base / "clones"
        result = clone(str(self.one), dest)
        self.assertTrue(result.ok, result.message)
        target = Path(result.output)
        self.assertTrue((target / "README.md").is_file())
        self.assertEqual(describe(target).branch, "main")

    def test_clone_refuses_a_non_empty_target(self) -> None:
        dest = self.base / "clones2"
        dest.mkdir()
        (dest / "alpha").mkdir()
        (dest / "alpha" / "keep.txt").write_text("keep\n")
        result = clone(str(self.one), dest)
        self.assertFalse(result.ok)
        self.assertIn("already exists", result.error)

    def test_clone_needs_a_url(self) -> None:
        result = clone("   ", self.base)
        self.assertFalse(result.ok)
        self.assertIn("URL", result.error)


class TestDialogAndSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-repodlg-"))
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        if GIT:
            make_repo(self.base, "gamma")

    def test_defaults(self) -> None:
        git_defaults = default_config()["git"]
        self.assertIn("clone_dir", git_defaults)
        self.assertIn("known_repos", git_defaults)
        self.assertIn("git_repos", default_config()["shortcuts"])
        self.assertTrue(str(clone_dir(self.core.config)))

    @unittest.skipUnless(GIT, "git is not installed")
    def test_dialog_lists_repos_and_opens_one(self) -> None:
        from nookfm.ui.dialogs.repo_list import RepoListDialog

        dlg = RepoListDialog(self.core, self.base)
        self.assertGreaterEqual(dlg._list.count(), 1)
        self.assertIn("gamma", dlg._list.item(0).text())
        dlg._list.setCurrentRow(0)
        dlg.open_selected()
        self.assertEqual(dlg.opened_path, self.base / "gamma")
        self.assertEqual(known_roots(self.core.config), [self.base / "gamma"])
        dlg.deleteLater()

    @unittest.skipUnless(GIT, "git is not installed")
    def test_dialog_clone_row(self) -> None:
        from nookfm.ui.dialogs.repo_list import RepoListDialog

        source = self.base / "gamma"
        dlg = RepoListDialog(self.core, self.base)
        dlg._url.setText(str(source))
        dlg._dest.setText(str(self.base / "clones"))
        dlg.do_clone()
        self.assertIn("Cloned", dlg._status.text())
        self.assertTrue((self.base / "clones" / "gamma" / "README.md").is_file())
        dlg.deleteLater()

    def test_git_manager_has_a_repositories_button(self) -> None:
        if not GIT:
            self.skipTest("git is not installed")
        from nookfm.ui.dialogs.git_manager import GitManagerDialog

        dlg = GitManagerDialog(self.core, self.base / "gamma")
        self.assertTrue(dlg._repos_btn.text().startswith("Repositories"))
        dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
