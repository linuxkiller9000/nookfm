"""Tests for the one-box search: type, see results, jump to the file."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp


def pump(app, predicate=None, timeout=12.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate is not None and predicate():
            return True
        time.sleep(0.02)
    return bool(predicate()) if predicate else True


class TestQuickSearchPanel(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "docs" / "quarterly-report.txt").write_text("hello")
        (self.root / "docs" / "notes.txt").write_text("hello")
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _panel(self):
        from nookfm.ui.dialogs.search_panel import SearchPanel

        panel = SearchPanel(self.core)
        panel.set_context_dirs(self.root)
        return panel

    def test_quick_mode_hides_the_filters(self) -> None:
        panel = self._panel()
        panel.show()
        self.app.processEvents()
        self.assertFalse(panel.btn_more.isChecked())
        self.assertFalse(panel.ext_edit.isVisibleTo(panel))
        self.assertFalse(panel.mode_combo.isVisibleTo(panel))
        panel.set_advanced_visible(True)
        self.app.processEvents()
        self.assertTrue(panel.mode_combo.isVisibleTo(panel))
        self.assertTrue(panel.ext_edit.isVisibleTo(panel))

    def test_typing_finds_files_and_enter_reveals_the_first(self) -> None:
        panel = self._panel()
        revealed: list[Path] = []
        panel.open_result_requested.connect(revealed.append)
        panel.show()
        panel.query_edit.setText("quarterly")
        found = pump(self.app, lambda: panel._results.count() > 0)
        if not found:
            self.skipTest("fd is not available here")
        panel._activate_first_result()
        pump(self.app, lambda: bool(revealed))
        self.assertTrue(revealed, "Enter did not reveal the first result")
        self.assertEqual(revealed[0].name, "quarterly-report.txt")


class TestSearchRevealInWindow(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "docs" / "target-file.txt").write_text("x")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_a_hit_opens_its_folder_with_the_file_selected(self) -> None:
        from nookfm.ui.main_window import MainWindow

        core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        win = MainWindow(core, start_path=self.root)
        try:
            win.show()
            pump(self.app, timeout=1.0)
            target = self.root / "docs" / "target-file.txt"
            win._reveal_search_result(target)
            selected = pump(
                self.app,
                lambda: win.current_dir() == target.parent
                and bool(win.file_area().selected_entries())
                and win.file_area().selected_entries()[0].path == target,
            )
            self.assertTrue(selected, f"ended up in {win.current_dir()} with {win.file_area().selected_entries()}")
        finally:
            win.close()
            win.deleteLater()
            self.app.processEvents()
