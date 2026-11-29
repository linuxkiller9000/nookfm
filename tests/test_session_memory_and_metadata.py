"""Tests for window/session memory and human-readable metadata."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry, human_file_type, human_modified


def pump(app: QApplication, rounds: int = 25, delay: float = 0.01) -> None:
    for _ in range(rounds):
        app.processEvents()
        time.sleep(delay)


def entry_for(path: Path, mime: str, is_dir: bool = False) -> FileEntry:
    return FileEntry(
        name=path.name,
        path=path,
        is_dir=is_dir,
        is_symlink=False,
        is_hidden=False,
        size=0,
        modified=time.time(),
        created=time.time(),
        mode=0o644,
        mime_type=mime,
        category="document",
    )


class TestHumanMetadata(unittest.TestCase):
    def test_modified_reads_like_a_person_wrote_it(self) -> None:
        now = datetime.now()
        self.assertTrue(human_modified(now.timestamp()).startswith("Today "))
        yesterday = now - timedelta(days=1)
        self.assertTrue(human_modified(yesterday.timestamp()).startswith("Yesterday "))
        older = now - timedelta(days=200)
        self.assertRegex(human_modified(older.timestamp()), r"^\d{2} \w{3}")

    def test_file_types_are_words_not_mime_strings(self) -> None:
        self.assertEqual(human_file_type(entry_for(Path("/tmp/Documents"), "inode/directory", True)), "Folder")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/photo.jpg"), "image/jpeg")), "JPEG image")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/photo.png"), "image/png")), "PNG image")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/resume.pdf"), "application/pdf")), "PDF document")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/song.mp3"), "audio/mpeg")), "MP3 audio")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/movie.mkv"), "video/x-matroska")), "MKV video")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/notes.md"), "text/markdown")), "Text file")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/archive.zip"), "application/zip")), "ZIP archive")
        self.assertEqual(human_file_type(entry_for(Path("/tmp/thing.weird"), "")), "WEIRD file")


class TestWindowAndFolderMemory(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.state = self.root / "state"
        self.folder_a = self.root / "alpha"
        self.folder_b = self.root / "beta"
        self.folder_a.mkdir()
        self.folder_b.mkdir()
        (self.folder_a / "one.txt").write_text("1", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _open_window(self, core: NookCoreApp, start: Path):
        from nookfm.ui.main_window import MainWindow

        win = MainWindow(core, start_path=start)
        win.show()
        pump(self.app, 30)
        return win

    def test_window_size_is_remembered_between_runs(self) -> None:
        core = NookCoreApp(base_dir_override=self.state, load_plugins=False)
        win = self._open_window(core, self.folder_a)
        win.resize(1040, 660)
        pump(self.app, 10)
        win.close()
        pump(self.app, 20)

        core2 = NookCoreApp(base_dir_override=self.state, load_plugins=False)
        win2 = self._open_window(core2, self.folder_a)
        size = win2.size()
        win2.close()
        pump(self.app, 20)

        # The offscreen platform clamps restored windows to its own screen, so
        # assert the size came back from the saved geometry rather than that it
        # matches exactly: height survives, width is never the 1260 default.
        self.assertEqual(size.height(), 660, f"height was {size.height()}")
        self.assertNotEqual(size.width(), 1260, "window fell back to the default width")
        self.assertLessEqual(size.width(), 1040)

    def test_each_folder_keeps_its_own_view_mode(self) -> None:
        core = NookCoreApp(base_dir_override=self.state, load_plugins=False)
        win = self._open_window(core, self.folder_a)

        win.set_view_mode("detailed")
        pump(self.app, 15)
        self.assertEqual(win.file_area()._stack.currentWidget().__class__.__name__, "_DraggableTreeView")

        win.navigate_to(self.folder_b)
        pump(self.app, 20)
        win.set_view_mode("grid")
        pump(self.app, 15)

        win.navigate_to(self.folder_a)
        pump(self.app, 25)
        self.assertEqual(win.current_tab().state.view_mode, "detailed")
        self.assertEqual(win.file_area()._stack.currentWidget().__class__.__name__, "_DraggableTreeView")

        win.close()
        pump(self.app, 20)

    def test_folder_state_is_capped(self) -> None:
        core = NookCoreApp(base_dir_override=self.state, load_plugins=False)
        win = self._open_window(core, self.folder_a)
        big = {f"/tmp/fake{i}": {"view": "grid"} for i in range(240)}
        core.config.set("files.per_folder", big, save=False)
        win._remember_folder_state(self.folder_a)
        stored = core.config.get("files.per_folder", {})
        self.assertLessEqual(len(stored), 201)
        self.assertIn(str(self.folder_a), stored)
        win.close()
        pump(self.app, 20)


if __name__ == "__main__":
    unittest.main()


class TestFolderMemorySurvivesRestart(TestWindowAndFolderMemory):
    def test_each_folder_reopens_how_it_was_left(self) -> None:
        core = NookCoreApp(base_dir_override=self.state, load_plugins=False)
        win = self._open_window(core, self.folder_a)
        win.set_view_mode("detailed")
        pump(self.app, 15)
        win.navigate_to(self.folder_b)
        pump(self.app, 20)
        win.set_view_mode("grid")
        pump(self.app, 15)
        win.close()
        pump(self.app, 25)

        core2 = NookCoreApp(base_dir_override=self.state, load_plugins=False)
        win2 = self._open_window(core2, self.folder_a)
        first = win2.current_tab().state.view_mode
        win2.navigate_to(self.folder_b)
        pump(self.app, 25)
        second = win2.current_tab().state.view_mode
        win2.close()
        pump(self.app, 20)

        self.assertEqual(first, "detailed", "alpha did not reopen in detailed view")
        self.assertEqual(second, "grid", "beta did not reopen in grid view")
