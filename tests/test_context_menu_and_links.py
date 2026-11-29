"""Compact context menus, link items, and pasting a web address as a link."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry
from nookfm.previews.cards import is_link_file, looks_like_url, read_link, write_link
from nookfm.ui.context_menus import ContextMenuBuilder


class _StubHandler:
    """Accepts any handler call the menu builder makes."""

    def __getattr__(self, name):
        return lambda *a, **k: None


def _entry(path: Path, is_dir: bool = False) -> FileEntry:
    return FileEntry(
        name=path.name,
        path=path,
        is_dir=is_dir,
        is_symlink=False,
        is_hidden=False,
        size=1,
        modified=0.0,
        created=0.0,
        mode=0o644,
        mime_type="audio/flac" if path.suffix == ".flac" else "text/plain",
        category="audio" if path.suffix == ".flac" else "document",
    )


class TestCompactContextMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-menu-"))
        self.core = NookCoreApp(base_dir_override=self.tmp / "state", load_plugins=False)
        self.builder = ContextMenuBuilder(self.core, _StubHandler())
        self.file = self.tmp / "song.flac"
        self.file.write_text("x")
        self.folder = self.tmp / "music"
        self.folder.mkdir()

    def _top_level(self, menu: QMenu) -> list[str]:
        return [a.text() for a in menu.actions() if a.text()]

    def _submenus(self, menu: QMenu) -> list[str]:
        return [a.menu().title() for a in menu.actions() if a.menu() is not None]

    def test_compact_file_menu_is_one_short_column(self) -> None:
        menu = QMenu()
        self.builder._build_file_menu(menu, _entry(self.file), self.tmp, compact=True)
        top = self._top_level(menu)
        subs = self._submenus(menu)
        self.assertIn("Copy as", subs)
        self.assertIn("Convert", subs)
        self.assertIn("More", subs)
        # the long-tail entries live one level down now
        for hidden in ("Copy Path", "Copy Filename", "Compute Hashes (MD5/SHA-1/SHA-256)",
                       "Conversion Options...", "Permissions...", "Properties", "Add Bookmark"):
            self.assertNotIn(hidden, top)
        self.assertLessEqual(len(top), 22, f"menu still long: {top}")

    def test_compact_folder_menu_groups_the_tail(self) -> None:
        menu = QMenu()
        self.builder._build_folder_menu(menu, _entry(self.folder, True), self.tmp, compact=True)
        top = self._top_level(menu)
        subs = self._submenus(menu)
        self.assertIn("Copy as", subs)
        self.assertIn("More", subs)
        for hidden in ("Open in New Window", "Search Inside Folder...", "Calculate Folder Size",
                       "Permissions...", "Properties", "Copy Path"):
            self.assertNotIn(hidden, top)

    def test_full_style_keeps_the_old_flat_menu(self) -> None:
        menu = QMenu()
        self.builder._build_file_menu(menu, _entry(self.file), self.tmp, compact=False)
        top = self._top_level(menu)
        self.assertIn("Copy Path", top)
        self.assertIn("Compute Hashes (MD5/SHA-1/SHA-256)", top)
        self.assertIn("Permissions...", top)

    def test_setting_switches_the_style(self) -> None:
        self.assertTrue(self.builder._compact())
        self.core.config.set("files.context_menu_style", "full")
        self.assertFalse(self.builder._compact())

    def test_empty_menu_offers_new_link(self) -> None:
        menu = QMenu()
        self.builder._build_empty_menu(menu, self.tmp)
        new_menu = next(a.menu() for a in menu.actions() if a.menu() is not None and a.menu().title() == "New")
        labels = [a.text() for a in new_menu.actions() if a.text()]
        self.assertIn("Link...", labels)
        self.assertIn("Folder...", labels)


class TestLinkItems(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-link-"))
        self.core = NookCoreApp(base_dir_override=self.tmp / "state", load_plugins=False)

    def test_write_link_creates_a_readable_link_item(self) -> None:
        path = write_link(self.tmp, "https://github.com/linuxkiller9000/nookfm")
        self.assertEqual(path.name, "nookfm.desktop")
        self.assertTrue(is_link_file(path))
        info = read_link(path)
        self.assertEqual(info.url, "https://github.com/linuxkiller9000/nookfm")
        self.assertEqual(info.host, "github.com")
        self.assertEqual(info.label, "nookfm")

    def test_write_link_adds_the_scheme_and_never_overwrites(self) -> None:
        first = write_link(self.tmp, "example.com/page")
        self.assertEqual(read_link(first).url, "https://example.com/page")
        second = write_link(self.tmp, "example.com/page")
        self.assertNotEqual(first, second)
        self.assertTrue(second.name.startswith("page (2)"))

    def test_url_detection(self) -> None:
        self.assertTrue(looks_like_url("https://a.example/b"))
        self.assertTrue(looks_like_url("example.com"))
        self.assertFalse(looks_like_url("not a url"))
        self.assertFalse(looks_like_url(""))

    def test_pasting_a_url_creates_a_link(self) -> None:
        from nookfm.ui.main_window import MainWindow

        win = MainWindow(self.core, start_path=self.tmp)
        win.show()
        QApplication.processEvents()
        self.app.clipboard().setText("https://example.com/article")
        self.assertTrue(win.paste_link_if_url(self.tmp))
        created = [p for p in self.tmp.iterdir() if is_link_file(p)]
        self.assertTrue(created)
        self.assertEqual(read_link(created[0]).url, "https://example.com/article")
        win.close()
        QApplication.processEvents()

    def test_pasting_plain_text_does_not_create_a_link(self) -> None:
        from nookfm.ui.main_window import MainWindow

        win = MainWindow(self.core, start_path=self.tmp)
        win.show()
        QApplication.processEvents()
        self.app.clipboard().setText("just some words")
        self.assertFalse(win.paste_link_if_url(self.tmp))
        self.assertEqual([p for p in self.tmp.iterdir() if is_link_file(p)], [])
        win.close()
        QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()


class TestRepoLinks(unittest.TestCase):
    def test_repo_slug_and_forge(self) -> None:
        from nookfm.previews.cards import LinkInfo

        a = LinkInfo(path=Path("x.desktop"), url="https://github.com/linuxkiller9000/nookfm.git")
        self.assertEqual(a.repo_slug, "linuxkiller9000/nookfm")
        self.assertEqual(a.forge, "GitHub")
        b = LinkInfo(path=Path("x.desktop"), url="https://github.com/linuxkiller9000")
        self.assertEqual((b.repo_slug, b.forge), ("", ""))
        c = LinkInfo(path=Path("x.desktop"), url="https://example.com/a/b")
        self.assertEqual(c.forge, "")

    def test_card_renders_for_repo_link(self) -> None:
        from PySide6.QtWidgets import QApplication

        from nookfm.previews.cards import LinkInfo
        from nookfm.ui.cards import link_card_pixmap

        QApplication.instance() or QApplication([])
        info = LinkInfo(path=Path("x.desktop"), url="https://github.com/a/b")
        self.assertFalse(link_card_pixmap(info, 160).isNull())


class TestQuickActions(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _menu(self, name: str, mime: str, on: bool = True) -> list[str]:
        tmp = Path(tempfile.mkdtemp(prefix="nookfm-qa-"))
        core = NookCoreApp(base_dir_override=tmp / "s", load_plugins=False)
        core.config.set("files.quick_actions", on)
        f = tmp / name
        f.write_text("x")
        e = _entry(f)
        object.__setattr__(e, "mime_type", mime) if False else None
        e = FileEntry(**{**e.__dict__, "mime_type": mime}) if hasattr(e, "__dict__") else e
        menu = QMenu()
        ContextMenuBuilder(core, _StubHandler())._build_file_menu(menu, e, tmp, compact=True)
        return [a.text() for a in menu.actions() if a.text()]

    def test_archive_gets_extract_here_on_top(self) -> None:
        self.assertTrue(any(t.startswith("Extract Here") for t in self._menu("a.zip", "application/zip")))

    def test_image_gets_copy_image(self) -> None:
        self.assertIn("Copy Image", self._menu("a.png", "image/png"))

    def test_setting_turns_them_off(self) -> None:
        top = self._menu("a.png", "image/png", on=False)
        self.assertNotIn("Copy Image", top)


class TestQueueAdd(unittest.TestCase):
    def test_enqueue_appends_and_keeps_current(self) -> None:
        from nookfm.ui.music_bar import PlayQueue

        q = PlayQueue([Path("a.mp3"), Path("b.mp3")])
        self.assertEqual(q.enqueue([Path("c.mp3")]), 1)
        self.assertEqual(len(q), 3)
        self.assertEqual(q.current(), Path("a.mp3"))
        self.assertEqual(q.next_track(), Path("b.mp3"))
        self.assertEqual(q.next_track(), Path("c.mp3"))
        self.assertEqual(q.enqueue([]), 0)

    def test_enqueue_in_shuffle_keeps_every_track_reachable(self) -> None:
        from nookfm.ui.music_bar import PlayQueue

        q = PlayQueue([Path(f"{i}.mp3") for i in range(3)], shuffle=True)
        q.enqueue([Path("x.mp3"), Path("y.mp3")])
        seen = {q.current()}
        for _ in range(4):
            seen.add(q.next_track())
        self.assertEqual(len(seen), 5)

    def test_audio_gets_add_to_queue_in_menu(self) -> None:
        TestQuickActions.setUpClass()
        self.assertIn("Add to Queue", TestQuickActions()._menu("a.flac", "audio/flac"))


class TestTextVideoQuickActions(unittest.TestCase):
    def test_menu_entries(self) -> None:
        TestQuickActions.setUpClass()
        qa = TestQuickActions()
        self.assertIn("Copy Text", qa._menu("n.txt", "text/plain"))
        self.assertIn("Copy Video Details", qa._menu("m.mkv", "video/x-matroska"))

    def test_read_text_limited(self) -> None:
        import tempfile

        from nookfm.filesystem.quickinfo import read_text_limited

        d = Path(tempfile.mkdtemp())
        (d / "a.txt").write_text("héllo")
        (d / "b.bin").write_bytes(b"ab\x00cd")
        (d / "big.txt").write_text("x" * 50)
        self.assertEqual(read_text_limited(d / "a.txt"), "héllo")
        self.assertIsNone(read_text_limited(d / "b.bin"))
        self.assertIsNone(read_text_limited(d / "big.txt", limit=10))
        self.assertIsNone(read_text_limited(d / "missing.txt"))

    def test_format_video_summary(self) -> None:
        from nookfm.filesystem.quickinfo import format_video_summary

        probe = {
            "streams": [{"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264", "avg_frame_rate": "24000/1001"}],
            "format": {"duration": "723.4"},
        }
        self.assertEqual(format_video_summary(probe, 50 * 1024 * 1024), "1920x1080, h264, 24 fps, 12:03, 50.0 MB")
        self.assertEqual(format_video_summary({}, 1024 * 1024), "1.0 MB")
