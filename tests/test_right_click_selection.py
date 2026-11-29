"""Right-click keeps a multi-selection when it lands on a selected item, and selects just one otherwise."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QContextMenuEvent
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from unittest import mock

from PySide6.QtWidgets import QApplication, QMenu

from nookfm.core.application import NookCoreApp
from nookfm.ui.main_window import MainWindow


def _spin(s=0.3):
    end = time.time() + s
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


class RightClickSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _setup(self):
        tmp = Path(tempfile.mkdtemp(prefix="nookfm-rc-"))
        for i in range(6):
            (tmp / f"f{i}.txt").write_text("x")
        core = NookCoreApp(base_dir_override=tmp / "state", load_plugins=False)
        win = MainWindow(core, start_path=tmp)
        win.resize(900, 600)
        win.show()
        self.addCleanup(win.close)
        _spin(0.8)
        return win

    def _check(self, mode):
        win = self._setup()
        from nookfm.ui.file_view import FileAreaWidget as FV

        fv = win.findChildren(FV)[0]
        fv.set_view_mode(mode)
        _spin(0.5)
        view = fv._active_item_view()
        fv.select_all()
        _spin(0.1)
        total = len(fv.selected_entries())
        self.assertGreaterEqual(total, 6)
        seen = []
        win._context_builder.show_menu = lambda _fa, _pos, entries, *a, **k: seen.append(len(entries))
        pos = view.visualRect(view.model().index(2, 0)).center()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        QApplication.sendEvent(view.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, view.viewport().mapToGlobal(pos)))
        _spin(0.1)
        self.assertEqual(len(fv.selected_entries()), total, f"{mode}: selection collapsed")
        self.assertEqual(seen[-1], total)
        # unselected item: only that one
        view.clearSelection()
        view.selectionModel().select(view.model().index(0, 0), view.selectionModel().SelectionFlag.Select | view.selectionModel().SelectionFlag.Rows)
        pos = view.visualRect(view.model().index(4, 0)).center()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        QApplication.sendEvent(view.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, view.viewport().mapToGlobal(pos)))
        _spin(0.1)
        self.assertEqual(len(fv.selected_entries()), 1)

    def test_right_click_does_not_open_in_single_click_mode(self):
        from nookfm.ui.file_view import FileAreaWidget as FV

        win = self._setup()
        win._core.config.set("general.click_mode", "single")
        fv = win.findChildren(FV)[0]
        fv.set_view_mode("grid")
        _spin(0.4)
        view = fv._active_item_view()
        opened = []
        fv.entry_activated.connect(opened.append)
        win._context_builder.show_menu = lambda *a, **k: None
        pos = view.visualRect(view.model().index(1, 0)).center()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        _spin(0.1)
        self.assertEqual(opened, [])
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
        _spin(0.1)
        self.assertEqual(len(opened), 1)

    def test_column_view_keeps_multi_selection(self):
        from nookfm.ui.file_view import FileAreaWidget as FV

        win = self._setup()
        fv = win.findChildren(FV)[0]
        fv.set_view_mode("column")
        _spin(0.6)
        lst = fv._column_layout.itemAt(fv._column_layout.count() - 2).widget()
        lst.selectAll()
        win._context_builder.show_menu = lambda *a, **k: None
        n = len(lst.selectedItems())
        self.assertGreaterEqual(n, 6)
        pos = lst.visualItemRect(lst.item(2)).center()
        QTest.mouseClick(lst.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        QApplication.sendEvent(lst.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, lst.viewport().mapToGlobal(pos)))
        _spin(0.1)
        self.assertEqual(len(lst.selectedItems()), n)
        self.assertEqual(len(fv.selected_entries()), n)

    def test_hover_does_not_collapse_a_group(self):
        from PySide6.QtCore import QPersistentModelIndex
        from nookfm.ui.file_view import FileAreaWidget as FV

        win = self._setup()
        win._core.config.set("general.click_mode", "single")
        win._core.config.set("files.hover_select_mode", "always")
        fv = win.findChildren(FV)[0]
        fv.set_view_mode("grid")
        _spin(0.4)
        view = fv._active_item_view()
        fv.select_all()
        total = len(fv.selected_entries())
        fv._hover_target = (fv._hover_epoch, view, QPersistentModelIndex(fv.model.index(3, 0)))
        fv._commit_hover_selection()
        self.assertEqual(len(fv.selected_entries()), total)
        view.clearSelection()
        fv._hover_target = (fv._hover_epoch, view, QPersistentModelIndex(fv.model.index(3, 0)))
        fv._commit_hover_selection()
        self.assertEqual(len(fv.selected_entries()), 1)

    def test_grid(self):
        self._check("grid")

    def test_detailed(self):
        self._check("detailed")


if __name__ == "__main__":
    unittest.main()
