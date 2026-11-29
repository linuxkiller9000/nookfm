"""Compact Rail: icons-only sidebar and bottom address bar, both plain options."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from nookfm.core.application import NookCoreApp
from nookfm.design import presets as P
from nookfm.ui.main_window import MainWindow
from nookfm.ui.navigation_sidebar import RAIL_WIDTH, rail_width


def _spin(app, secs=0.4):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class CompactRailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.core = NookCoreApp(base_dir_override=Path(self.tmp.name), load_plugins=False)
        self.win = MainWindow(self.core, start_path=Path.home())
        self.win.resize(1100, 640)
        self.win.show()
        _spin(self.app)

    def tearDown(self):
        self.win.close()
        self.tmp.cleanup()

    def test_defaults_off(self):
        self.assertFalse(self.core.config.get("sidebars.icons_only"))
        self.assertEqual(self.core.config.get("appearance.address_bar_position"), "top")
        self.assertGreater(self.win.sidebar.width(), 100)

    def test_icons_only_toggle_and_tooltips(self):
        self.core.config.set("sidebars.icons_only", True)
        _spin(self.app)
        sb = self.win.sidebar
        self.assertEqual(sb.width(), RAIL_WIDTH)
        home = [b for b in sb.findChildren(QPushButton) if b.property("rail_text") == "Home"][0]
        self.assertEqual(home.text(), "")
        self.assertIn("Home", home.toolTip())
        headers = [b for b in sb.findChildren(QPushButton) if b.property("section_id") is not None]
        self.assertTrue(headers and all(not h.isVisible() for h in headers))
        self.core.config.set("sidebars.icons_only", False)
        _spin(self.app)
        self.assertGreater(sb.width(), 100)
        home = [b for b in sb.findChildren(QPushButton) if b.text() == "Home"]
        self.assertTrue(home)

    def test_rail_width_and_icon_size_settings(self):
        self.assertEqual(RAIL_WIDTH, 40)
        self.core.config.set("sidebars.icons_only", True)
        _spin(self.app)
        self.assertEqual(self.win.sidebar.width(), 40)
        self.core.config.set("sidebars.rail_width", 52)
        self.core.config.set("sidebars.rail_icon_size", 22)
        _spin(self.app)
        self.assertEqual(self.win.sidebar.width(), 52)
        btn = [b for b in self.win.sidebar.findChildren(QPushButton) if b.property("rail_text") == "Home"][0]
        self.assertEqual(btn.iconSize().width(), 22)
        self.core.config.set("sidebars.rail_width", 5)
        self.assertEqual(rail_width(self.core.config), 32)

    def test_current_place_marked_in_rail(self):
        self.core.config.set("sidebars.icons_only", True)
        _spin(self.app)
        self.win.sidebar.mark_current(Path.home())
        cur = [b for b in self.win.sidebar.findChildren(QPushButton) if b.property("current") == "true"]
        self.assertEqual(len(cur), 1)

    def test_address_bar_bottom_and_back(self):
        root = self.win._root_layout
        self.core.config.set("appearance.address_bar_position", "bottom")
        _spin(self.app)
        self.assertEqual(root.indexOf(self.win.toolbar), root.indexOf(self.win._status_bar) - 1)
        self.assertGreater(self.win.toolbar.y(), self.win.splitter.y())
        self.core.config.set("appearance.address_bar_position", "top")
        _spin(self.app)
        self.assertLess(self.win.toolbar.y(), self.win.splitter.y())

    def test_preset_sets_and_other_preset_resets(self):
        P.apply_preset(self.core.config, "compact_rail")
        _spin(self.app)
        self.assertTrue(self.core.config.get("sidebars.icons_only"))
        self.assertEqual(self.core.config.get("appearance.address_bar_position"), "bottom")
        self.assertEqual(self.win.sidebar.width(), RAIL_WIDTH)
        P.apply_preset(self.core.config, "atlas")
        _spin(self.app)
        self.assertFalse(self.core.config.get("sidebars.icons_only"))
        self.assertGreater(self.win.sidebar.width(), 100)
        self.assertLess(self.win.toolbar.y(), self.win.splitter.y())


if __name__ == "__main__":
    unittest.main()
