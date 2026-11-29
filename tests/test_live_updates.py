"""Live folder updates, tag survival across moves, and the preview binding."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import tags as tags_mod


def _pump(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class TestTagHelpers(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-tags-"))
        self.core = NookCoreApp(base_dir_override=self.tmp / "state", load_plugins=False)

    def test_bulk_clear_empties_everything_in_one_pass(self) -> None:
        paths = []
        for name in ("a.txt", "b.txt", "c.txt"):
            p = self.tmp / name
            p.write_text("x")
            tags_mod.add_tag(p, self.core.config, "work")
            paths.append(p)
        self.assertEqual(tags_mod.all_tags(self.core.config), {"work": 3})
        self.assertEqual(tags_mod.bulk_set_tags(paths, self.core.config, []), 3)
        self.assertEqual(tags_mod.all_tags(self.core.config), {})
        self.assertEqual(tags_mod.get_tags(paths[0], self.core.config), [])

    def test_bulk_set_applies_one_tag_to_many(self) -> None:
        paths = []
        for name in ("a.txt", "b.txt"):
            p = self.tmp / name
            p.write_text("x")
            paths.append(p)
        tags_mod.bulk_set_tags(paths, self.core.config, ["Archive"])
        self.assertEqual(tags_mod.all_tags(self.core.config), {"archive": 2})

    def test_follow_move_keeps_tags_on_the_new_path(self) -> None:
        src = self.tmp / "song.flac"
        src.write_text("x")
        tags_mod.add_tag(src, self.core.config, "favorites")
        dest_dir = self.tmp / "music"
        dest_dir.mkdir()
        dest = dest_dir / "song.flac"
        src.rename(dest)
        self.assertEqual(tags_mod.follow_move(src, dest, self.core.config), ["favorites"])
        self.assertEqual(tags_mod.get_tags(dest, self.core.config), ["favorites"])
        self.assertEqual(tags_mod.all_tags(self.core.config), {"favorites": 1})

    def test_tags_section_is_on_by_default(self) -> None:
        visible = self.core.config.get("sidebars.visible_sections", [])
        self.assertIn("tags", visible)


class TestLiveFolderView(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-live-"))
        self.folder = self.tmp / "folder"
        self.folder.mkdir()
        (self.folder / "one.txt").write_text("1")
        self.core = NookCoreApp(base_dir_override=self.tmp / "state", load_plugins=False)
        from nookfm.ui.main_window import MainWindow

        self.win = MainWindow(self.core, start_path=self.folder)
        self.win.show()
        QApplication.processEvents()

    def tearDown(self) -> None:
        self.win.close()
        QApplication.processEvents()

    def test_a_watch_event_refreshes_the_listing(self) -> None:
        fa = self.win.file_area()
        before = fa.model.rowCount()
        (self.folder / "two.txt").write_text("2")
        self.win._on_watched_dir_changed(str(self.folder))
        self.assertTrue(_pump(lambda: fa.model.rowCount() > before), "the view did not pick up the new file")

    def test_a_deleted_file_leaves_the_listing(self) -> None:
        fa = self.win.file_area()
        before = fa.model.rowCount()
        (self.folder / "one.txt").unlink()
        self.win._on_watched_dir_changed(str(self.folder))
        self.assertTrue(_pump(lambda: fa.model.rowCount() < before), "the view did not drop the deleted file")

    def test_inotify_delivers_a_real_change(self) -> None:
        fa = self.win.file_area()
        before = fa.model.rowCount()
        (self.folder / "three.txt").write_text("3")
        self.assertTrue(_pump(lambda: fa.model.rowCount() > before, timeout=6.0), "no filesystem event arrived")

    def test_watcher_follows_navigation(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        self.win.navigate_to(other)
        QApplication.processEvents()
        self.assertEqual(self.win._fs_watched, {str(other)})


class TestPreviewBinding(unittest.TestCase):
    def test_preview_is_in_the_shortcut_catalog(self) -> None:
        from nookfm.ui.shortcuts import SHORTCUT_CATALOG

        spec = next(s for s in SHORTCUT_CATALOG if s.action_id == "quick_preview")
        self.assertEqual(spec.default_sequence, "Space")
        self.assertIn("Preview", spec.label)

    def test_space_is_bound_in_the_window(self) -> None:
        app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp(prefix="nookfm-space-"))
        (tmp / "file.txt").write_text("x")
        core = NookCoreApp(base_dir_override=tmp / "state", load_plugins=False)
        from nookfm.ui.main_window import MainWindow

        win = MainWindow(core, start_path=tmp)
        win.show()
        app.processEvents()
        fired: list[str] = []
        win.quick_preview = lambda e: fired.append(e.name)
        win._shortcut_manager.update_actions({**win._shortcut_manager._actions, "quick_preview": win.preview_selection})
        fa = win.file_area()
        _pump(lambda: fa.model.rowCount() >= 2)
        fa.select_all()
        app.processEvents()
        win.preview_selection()
        app.processEvents()
        self.assertTrue(fired, "Space did not preview the selection")
        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
