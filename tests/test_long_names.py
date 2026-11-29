"""Long names: extension kept, full name readable on hover, modes switch, hover-open setting."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui import name_display as ND
from nookfm.ui.main_window import MainWindow

LONG = "quarterly_financial_report_final_version_2026_reviewed_by_legal_team.pdf"


def _spin(secs=0.6):
    end = time.time() + secs
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


class NameHelpersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_elide_keeps_extension(self):
        fm = QFontMetrics(QFont())
        out = ND.elide_keep_ext(fm, LONG, 120)
        self.assertTrue(out.endswith(".pdf"))
        self.assertLess(len(out), len(LONG))
        self.assertEqual(ND.elide_keep_ext(fm, "a.txt", 300), "a.txt")

    def test_wrap_lines_limited(self):
        fm = QFontMetrics(QFont())
        lines = ND.wrap_name_lines(fm, LONG, 90, 3)
        self.assertLessEqual(len(lines), 3)
        self.assertGreater(len(lines), 1)
        self.assertEqual(len(ND.wrap_name_lines(fm, "a.txt", 200, 3)), 1)


class NameViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _win(self, mode="expand", **cfg):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        d = root / "d"
        d.mkdir()
        (d / LONG).write_text("x")
        (d / "short.txt").write_text("x")
        core = NookCoreApp(base_dir_override=root / "s", load_plugins=False)
        core.config.set("files.default_view", "grid", save=False)
        core.config.set("files.name_display", mode, save=False)
        for k, v in cfg.items():
            core.config.set(k, v, save=False)
        win = MainWindow(core, start_path=d)
        win.resize(1000, 640)
        win.show()
        _spin(1.5)
        self.addCleanup(win.close)
        self.addCleanup(self.tmp.cleanup)
        return win

    def _row(self, view, name):
        m = view.model()
        for r in range(m.rowCount(view.rootIndex())):
            ix = m.index(r, 0, view.rootIndex())
            if ix.data(Qt.ItemDataRole.EditRole) == name:
                return ix
        self.fail("row not found")

    def test_overlay_for_cut_name_only(self):
        win = self._win("expand")
        fa = win.file_area()
        v = fa._grid_view
        ctl = fa._name_hover[v]
        QTest.mouseMove(v.viewport(), v.visualRect(self._row(v, LONG)).center())
        _spin(0.8)
        self.assertTrue(ctl._overlay.isVisible())
        self.assertIn("quarterly", ctl._overlay.text().replace("\u200b", ""))
        QTest.mouseMove(v.viewport(), v.visualRect(self._row(v, "short.txt")).center())
        _spin(0.8)
        self.assertFalse(ctl._overlay.isVisible())

    def test_overlay_moves_no_items(self):
        win = self._win("expand")
        v = win.file_area()._grid_view
        before = [v.visualRect(v.model().index(r, 0, v.rootIndex())) for r in range(2)]
        QTest.mouseMove(v.viewport(), v.visualRect(self._row(v, LONG)).center())
        _spin(0.8)
        after = [v.visualRect(v.model().index(r, 0, v.rootIndex())) for r in range(2)]
        self.assertEqual(before, after)

    def test_tooltip_mode_has_no_overlay(self):
        win = self._win("tooltip")
        fa = win.file_area()
        v = fa._grid_view
        QTest.mouseMove(v.viewport(), v.visualRect(self._row(v, LONG)).center())
        _spin(0.8)
        self.assertFalse(fa._name_hover[v]._overlay.isVisible())

    def test_wrap_mode_taller_cards(self):
        win = self._win("wrap")
        self.assertEqual(win.file_area()._grid_delegate._label_lines, 3)
        win2 = self._win("middle")
        self.assertEqual(win2.file_area()._grid_delegate._label_lines, 2)

    def test_hover_open_single_click(self):
        win = self._win("expand", **{"files.hover_open": True})
        fa = win.file_area()
        self.assertEqual(fa._click_mode(), "single")
        win2 = self._win("expand", **{"files.hover_open": False, "general.click_mode": "double"})
        self.assertEqual(win2.file_area()._click_mode(), "double")


if __name__ == "__main__":
    unittest.main()
