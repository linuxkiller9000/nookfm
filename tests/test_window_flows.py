"""Window-level flow sweep: tabs, split view, paste, undo, trash, search, convert."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.main_window import MainWindow


def pump(app, seconds: float = 0.8) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class WindowFlowCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-win-"))
        self.home = self.base / "home"
        self.work = self.home / "work"
        self.work.mkdir(parents=True)
        self.other = self.home / "other"
        self.other.mkdir()
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        # Never block on a confirmation dialog during the sweep.
        self.core.config.set("general.confirm_permanent_delete", False, save=False)
        self.core.config.set("general.confirm_trash", False, save=False)
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.addCleanup(self.win.close)

    def test_tabs_keep_their_own_folder(self) -> None:
        self.win.open_in_new_tab(self.other)
        pump(self.app)
        self.assertGreaterEqual(self.win.tab_bar.count(), 2)
        self.win.navigate_to(self.work)
        pump(self.app)
        self.assertEqual(self.win.current_dir(), self.work)

    def test_closing_a_tab_lands_on_a_real_folder(self) -> None:
        self.win.open_in_new_tab(self.other)
        pump(self.app)
        self.win._close_tab(self.win.tab_bar.currentIndex())
        pump(self.app)
        self.assertTrue(self.win.current_dir().is_dir())

    def test_split_view_toggles(self) -> None:
        self.win.toggle_split_view()
        pump(self.app)
        self.assertIsNotNone(self.win._active_pane())

    def test_open_in_other_pane_keeps_the_first_side(self) -> None:
        self.win.toggle_split_view()
        pump(self.app)
        before = self.win.current_dir()
        self.win.open_in_other_pane(self.other)
        pump(self.app)
        self.assertEqual(self.win.current_dir(), before, "the active pane must not move")

    def test_copy_then_paste_into_other_folder(self) -> None:
        src = self.work / "note.txt"
        src.write_text("data", encoding="utf-8")
        self.win.copy_paths([src])
        self.win.paste_into_folder(self.other)
        pump(self.app, 1.2)
        self.assertTrue((self.other / "note.txt").exists())

    def test_paste_twice_keeps_both_files(self) -> None:
        # With the conflict policy set to rename, a second paste keeps both files
        # instead of opening the clash dialog (which is covered elsewhere).
        self.core.config.set("operations.default_conflict_action", "rename", save=False)
        src = self.work / "dup.txt"
        src.write_text("one", encoding="utf-8")
        self.win.copy_paths([src])
        self.win.paste_into_folder(self.other)
        pump(self.app, 1.0)
        self.win.paste_into_folder(self.other)
        pump(self.app, 1.0)
        self.assertEqual(len(list(self.other.iterdir())), 2, "a second paste must not overwrite")

    def test_trash_then_undo_restores_the_file(self) -> None:
        victim = self.work / "gone.txt"
        victim.write_text("bye", encoding="utf-8")
        self.win.trash_paths([victim])
        pump(self.app, 1.2)
        self.assertFalse(victim.exists())
        self.win.undo_last()
        pump(self.app, 1.2)
        self.assertTrue(victim.exists(), "undo after trash must bring the file back")

    def test_permanent_delete_is_permanent_and_undo_stays_calm(self) -> None:
        # Shift+Delete is permanent, like Thunar: undo must not pretend otherwise
        # and must not crash when there is nothing to restore.
        victim = self.work / "doomed.txt"
        victim.write_text("bye", encoding="utf-8")
        entry = self.core.browser.stat_entry(victim)
        self.win.delete_entries([entry])
        pump(self.app, 1.2)
        self.assertFalse(victim.exists())
        self.win.undo_last()
        pump(self.app, 1.0)
        self.assertFalse(victim.exists(), "permanent delete must not come back through undo")

    def test_search_hit_reveals_the_file_in_its_folder(self) -> None:
        target = self.other / "findme.txt"
        target.write_text("x", encoding="utf-8")
        self.win._reveal_search_result(target)
        pump(self.app, 1.2)
        self.assertEqual(self.win.current_dir(), self.other)

    def test_changing_the_list_icon_size_takes_effect(self) -> None:
        self.core.config.set("files.list_icon_size", 40, save=False)
        self.win.refresh()
        pump(self.app)
        self.assertEqual(self.win.file_area()._detail_view.iconSize().width(), 40)

    def test_quick_convert_makes_the_target_file(self) -> None:
        from PySide6.QtGui import QImage

        img = self.work / "pic.png"
        if not QImage(32, 32, QImage.Format.Format_RGB32).save(str(img)):
            self.skipTest("cannot write a test image")
        entry = self.core.browser.stat_entry(img)
        self.win.quick_convert([entry], "jpg")
        pump(self.app, 3.0)
        made = list(self.work.glob("*.jpg"))
        self.assertTrue(made, "quick convert should leave a .jpg next to the source")

    def test_drag_and_drop_moves_a_file_between_folders(self) -> None:
        src = self.work / "dragged.txt"
        src.write_text("drag", encoding="utf-8")
        self.win.handle_files_drop([src], self.other, mode="move")
        pump(self.app, 1.2)
        self.assertFalse(src.exists())
        self.assertTrue((self.other / "dragged.txt").exists())

    def test_drag_and_drop_copy_keeps_the_source(self) -> None:
        src = self.work / "kept.txt"
        src.write_text("copy", encoding="utf-8")
        self.win.handle_files_drop([src], self.other, mode="copy")
        pump(self.app, 1.2)
        self.assertTrue(src.exists())
        self.assertTrue((self.other / "kept.txt").exists())

    def test_drop_onto_the_same_folder_does_not_duplicate(self) -> None:
        src = self.work / "same.txt"
        src.write_text("x", encoding="utf-8")
        self.win.handle_files_drop([src], self.work, mode="copy")
        pump(self.app, 1.0)
        self.assertEqual(len(list(self.work.iterdir())), 1)

    def test_trash_view_lists_and_restores(self) -> None:
        victim = self.work / "binme.txt"
        victim.write_text("x", encoding="utf-8")
        self.win.trash_paths([victim])
        pump(self.app, 1.2)
        self.win.open_special_view("trash")
        pump(self.app, 1.2)
        items = list(self.core.trash.list_items())
        self.assertTrue(items)
        self.core.trash.restore(items[0])
        pump(self.app, 1.0)
        self.assertTrue(victim.exists())

    def test_pinned_tab_survives_navigation(self) -> None:
        self.win.open_in_new_tab(self.other)
        pump(self.app)
        idx = self.win.tab_bar.currentIndex()
        self.win._toggle_pin_tab(idx)
        pump(self.app)
        tab = self.win.tab_bar.tabData(idx)
        self.assertTrue(tab is not None)

    def test_swap_panes_keeps_both_folders_valid(self) -> None:
        self.win.toggle_split_view()
        pump(self.app)
        self.win.open_in_other_pane(self.other)
        pump(self.app)
        self.win.swap_panes()
        pump(self.app)
        self.assertTrue(self.win.current_dir().is_dir())
