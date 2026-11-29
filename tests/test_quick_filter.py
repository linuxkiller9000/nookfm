"""Quick filter: narrow the current view by name as you type."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.ui.main_window import MainWindow


def pump(app, seconds: float = 0.4) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class QuickFilterCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-filter-"))
        self.work = self.base / "home" / "work"
        self.work.mkdir(parents=True)
        for name in ["alpha.txt", "alphabet.md", "beta.txt", "gamma.py", "ALPHA2.log"]:
            (self.work / name).write_text("x", encoding="utf-8")
        (self.work / "subdir").mkdir()
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.addCleanup(self.win.close)

    def names(self) -> list[str]:
        return [e.name for e in self.win.file_area().model._entries]

    def test_typing_narrows_the_view(self) -> None:
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        self.assertFalse(area._filter_row.isHidden())
        area._filter_edit.setText("alpha")
        pump(self.app)
        self.assertEqual(sorted(self.names()), ["ALPHA2.log", "alpha.txt", "alphabet.md"])
        self.assertEqual(area._filter_count.text(), "3 of 6")

    def test_filter_is_case_insensitive_and_matches_folders(self) -> None:
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        area._filter_edit.setText("SUB")
        pump(self.app)
        self.assertEqual(self.names(), ["subdir"])

    def test_clearing_restores_every_entry(self) -> None:
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        area._filter_edit.setText("beta")
        pump(self.app)
        self.assertEqual(self.names(), ["beta.txt"])
        area.clear_filter()
        pump(self.app)
        self.assertEqual(len(self.names()), 6)
        self.assertTrue(area._filter_row.isHidden())
        self.assertEqual(area._filter_count.text(), "")

    def test_no_match_shows_an_empty_state_and_escaping_clears_it(self) -> None:
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        area._filter_edit.setText("zzzz-nothing")
        pump(self.app)
        self.assertEqual(self.names(), [])
        self.assertIs(area._stack.currentWidget(), area._empty_state)
        self.assertIn("filter", area._empty_state.title_label.text().lower())
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtCore import QEvent

        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        area.keyPressEvent(event)
        pump(self.app)
        self.assertEqual(len(self.names()), 6)

    def test_filter_stays_on_when_the_view_mode_changes(self) -> None:
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        area._filter_edit.setText("gamma")
        pump(self.app)
        area.set_view_mode("list")
        pump(self.app)
        self.assertEqual(self.names(), ["gamma.py"])

    def test_shortcut_is_registered_and_bound(self) -> None:
        self.assertEqual(DEFAULT_SHORTCUTS["quick_filter"], "Ctrl+Shift+F")
        self.assertTrue(hasattr(self.win.file_area(), "toggle_filter_bar"))
        self.assertIn("quick_filter", self.core.config.get("shortcuts", {}))

    def test_navigating_clears_filter_unless_setting_keeps_it(self) -> None:
        other = self.base / "home" / "other"
        other.mkdir()
        (other / "alpha-in-other.txt").write_text("x", encoding="utf-8")
        (other / "zzz.txt").write_text("x", encoding="utf-8")
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        area._filter_edit.setText("alpha")
        pump(self.app)
        self.win.navigate_to(other)
        pump(self.app)
        self.assertEqual(len(self.names()), 2)
        self.core.config.set("files.quick_filter_keep_on_navigate", True, save=False)
        area.toggle_filter_bar(True)
        area._filter_edit.setText("alpha")
        pump(self.app)
        self.win.navigate_to(self.work)
        pump(self.app)
        self.assertEqual(len(self.names()), 3)

    def test_setting_disables_the_bar(self) -> None:
        self.core.config.set("files.quick_filter_enabled", False, save=False)
        self.win.file_area().toggle_filter_bar(True)
        self.assertTrue(self.win.file_area()._filter_row.isHidden())


if __name__ == "__main__":
    unittest.main()
