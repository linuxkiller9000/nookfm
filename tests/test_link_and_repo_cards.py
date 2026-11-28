"""Link and repository cards: parsing, painting, and the file area wiring."""

from __future__ import annotations

import os
import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.git import status as git_status
from nookfm.previews.cards import is_link_file, read_link
from nookfm.ui.cards import cards_supported, link_card_pixmap, repo_card_pixmap


def git_available() -> bool:
    return git_status.git_available()


def run_git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=Test", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


class LinkParsingCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-links-"))

    def test_url_file(self) -> None:
        path = self.dir / "docs.url"
        path.write_text("[InternetShortcut]\nURL=https://www.example.org/guide/start\nIconFile=/tmp/x.png\n", encoding="utf-8")
        info = read_link(path)
        self.assertIsNotNone(info)
        self.assertEqual(info.url, "https://www.example.org/guide/start")
        self.assertEqual(info.host, "example.org")
        self.assertEqual(info.label, "docs")
        self.assertEqual(info.target, "/guide/start")

    def test_bare_url_file(self) -> None:
        path = self.dir / "bare.url"
        path.write_text("https://nook.example/path\n", encoding="utf-8")
        info = read_link(path)
        self.assertIsNotNone(info)
        self.assertEqual(info.host, "nook.example")

    def test_webloc_file(self) -> None:
        path = self.dir / "site.webloc"
        path.write_bytes(plistlib.dumps({"URL": "https://floss.social/@nook"}))
        info = read_link(path)
        self.assertIsNotNone(info)
        self.assertEqual(info.url, "https://floss.social/@nook")
        self.assertEqual(info.host, "floss.social")

    def test_desktop_link_file(self) -> None:
        path = self.dir / "launch.desktop"
        path.write_text(
            "[Desktop Entry]\nType=Link\nName=Nook Docs\nURL=https://docs.nook.example/\nIcon=web-browser\n",
            encoding="utf-8",
        )
        info = read_link(path)
        self.assertIsNotNone(info)
        self.assertEqual(info.title, "Nook Docs")
        self.assertEqual(info.label, "Nook Docs")
        self.assertEqual(info.icon, "web-browser")

    def test_desktop_launcher_without_url_is_not_a_link(self) -> None:
        path = self.dir / "app.desktop"
        path.write_text("[Desktop Entry]\nType=Application\nName=Editor\nExec=editor %f\n", encoding="utf-8")
        self.assertIsNone(read_link(path))

    def test_plain_file_is_not_a_link(self) -> None:
        path = self.dir / "notes.txt"
        path.write_text("hello\n", encoding="utf-8")
        self.assertFalse(is_link_file(path))
        self.assertIsNone(read_link(path))

    def test_empty_shortcut_is_ignored(self) -> None:
        path = self.dir / "empty.url"
        path.write_text("[InternetShortcut]\n", encoding="utf-8")
        self.assertIsNone(read_link(path))


class RepoSummaryCase(unittest.TestCase):
    def setUp(self) -> None:
        git_status.clear_summary_cache()
        self.root = Path(tempfile.mkdtemp(prefix="nookfm-repo-"))
        if git_available():
            run_git(self.root, "init", "-b", "work")

    def test_summary_of_a_clean_repo(self) -> None:
        if not git_available():
            self.skipTest("git is not installed")
        (self.root / "a.txt").write_text("one\n", encoding="utf-8")
        run_git(self.root, "add", "a.txt")
        run_git(self.root, "commit", "-m", "first")
        summary = git_status.summarize_repo(self.root)
        self.assertIsNotNone(summary)
        self.assertEqual(summary.branch, "work")
        self.assertFalse(summary.dirty)
        self.assertEqual(summary.badge, "clean")

    def test_summary_counts_changes_and_untracked(self) -> None:
        if not git_available():
            self.skipTest("git is not installed")
        (self.root / "a.txt").write_text("one\n", encoding="utf-8")
        run_git(self.root, "add", "a.txt")
        run_git(self.root, "commit", "-m", "first")
        (self.root / "a.txt").write_text("two\n", encoding="utf-8")
        (self.root / "new.txt").write_text("fresh\n", encoding="utf-8")
        summary = git_status.summarize_repo(self.root, use_cache=False)
        self.assertTrue(summary.dirty)
        self.assertEqual(summary.changes, 1)
        self.assertEqual(summary.untracked, 1)
        self.assertEqual(summary.badge, "2 changed")

    def test_plain_folder_has_no_summary(self) -> None:
        plain = Path(tempfile.mkdtemp(prefix="nookfm-plain-"))
        self.assertIsNone(git_status.summarize_repo(plain))
        self.assertFalse(git_status.is_git_repo_dir(plain))

    def test_cached_lookup_only_answers_after_a_read(self) -> None:
        if not git_available():
            self.skipTest("git is not installed")
        self.assertIsNone(git_status.cached_repo_summary(self.root))
        git_status.summarize_repo(self.root)
        self.assertIsNotNone(git_status.cached_repo_summary(self.root))


class CardPaintingCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-cardpaint-"))
        self.link = self.dir / "site.url"
        self.link.write_text("[InternetShortcut]\nURL=https://example.org/a/very/long/path/that/keeps/going\n", encoding="utf-8")

    def test_link_card_paints(self) -> None:
        info = read_link(self.link)
        pix = link_card_pixmap(info, 96)
        self.assertEqual((pix.width(), pix.height()), (96, 96))
        self.assertFalse(pix.isNull())

    def test_repo_card_paints(self) -> None:
        summary = git_status.RepoSummary(root=self.dir, name="nookfm", branch="main", changes=2, untracked=1)
        pix = repo_card_pixmap(summary, 128)
        self.assertEqual((pix.width(), pix.height()), (128, 128))
        self.assertFalse(pix.isNull())

    def test_cards_are_clamped_to_a_readable_size(self) -> None:
        info = read_link(self.link)
        pix = link_card_pixmap(info, 16)
        self.assertEqual(pix.width(), 44)
        self.assertTrue(cards_supported(56))
        self.assertFalse(cards_supported(32))

    def test_small_tiles_use_the_compact_card(self) -> None:
        info = read_link(self.link)
        pix = link_card_pixmap(info, 56)
        self.assertEqual(pix.width(), 56)
        self.assertFalse(pix.isNull())


class CardWiringCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-cardwire-"))
        self.work = self.base / "work"
        self.work.mkdir(parents=True)
        (self.work / "docs.url").write_text("[InternetShortcut]\nURL=https://example.org/docs\n", encoding="utf-8")
        self.repo = self.work / "project"
        self.repo.mkdir()
        if git_available():
            run_git(self.repo, "init", "-b", "main")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.core.config.set("appearance.thumbnail_size", 96)

    def _view(self):
        from nookfm.ui.file_view import FileAreaWidget

        view = FileAreaWidget(self.core)
        entries = self.core.browser.list_directory(self.work)
        view.set_directory_entries(self.work, entries)
        view.model.set_theme_hints("#38bdf8", True, True)
        return view, {e.name: e for e in entries}

    def test_link_file_gets_a_card(self) -> None:
        view, by_name = self._view()
        self.assertIsNotNone(view.model._card_icon(by_name["docs.url"]))

    def test_link_cards_switch_off(self) -> None:
        self.core.config.set("appearance.link_cards", False)
        view, by_name = self._view()
        self.assertIsNone(view.model._card_icon(by_name["docs.url"]))

    def test_repo_folder_card_needs_a_read_first(self) -> None:
        if not git_available():
            self.skipTest("git is not installed")
        view, by_name = self._view()
        git_status.clear_summary_cache()
        self.assertIsNone(view.model._card_icon(by_name["project"]))
        git_status.summarize_repo(self.repo)
        view.model._thumb_cache.clear()
        self.assertIsNotNone(view.model._card_icon(by_name["project"]))

    def test_repo_cards_switch_off(self) -> None:
        if not git_available():
            self.skipTest("git is not installed")
        git_status.summarize_repo(self.repo)
        self.core.config.set("appearance.repo_cards", False)
        view, by_name = self._view()
        self.assertIsNone(view.model._card_icon(by_name["project"]))

    def test_settings_defaults_exist(self) -> None:
        for key in ("appearance.link_cards", "appearance.repo_cards", "appearance.repo_card_changes"):
            self.assertTrue(self.core.config.get(key, None) is not None, key)


if __name__ == "__main__":
    unittest.main()
