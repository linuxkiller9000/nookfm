"""Sidebar and right panel customization: order, names, icons, density, side, tabs, reset."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from nookfm.core.application import NookCoreApp
from nookfm.settings.pages.core_pages import _reset_sidebars
from nookfm.ui.main_window import MainWindow


def pump(app, seconds: float = 0.6) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class SidebarCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-sidebar-"))
        self.work = self.base / "work"
        self.work.mkdir()
        (self.work / "a.txt").write_text("x")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.core.config.set("sidebars.visible_sections", ["places", "library", "tags", "bookmarks"], save=False)
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.addCleanup(self.win.close)

    def order(self) -> list[str]:
        return list(self.win.sidebar._sections.keys())

    def test_section_order_is_applied(self) -> None:
        self.core.config.set("sidebars.section_order", ["tags", "library", "places", "bookmarks"], save=False)
        self.win.sidebar.rebuild()
        pump(self.app)
        self.assertEqual(self.order()[:2], ["tags", "library"])

    def test_section_can_be_renamed(self) -> None:
        self.core.config.set("sidebars.section_titles", {"library": "Quick Access"}, save=False)
        self.win.sidebar.rebuild()
        pump(self.app)
        label = self.win.sidebar._sections["library"].header_btn.text()
        self.assertIn("QUICK ACCESS", label)

    def test_icons_can_be_turned_off(self) -> None:
        self.core.config.set("sidebars.show_icons", False, save=False)
        self.win.sidebar.rebuild()
        pump(self.app)
        icons = [b.icon().isNull() for b in self.win.sidebar._sections["library"].findChildren(QPushButton)]
        self.assertTrue(all(icons))

    def test_density_changes_padding(self) -> None:
        from nookfm.design.parts import CLASSIC, set_part_style

        set_part_style(self.core.config, "sidebar", CLASSIC)
        self.core.config.set("sidebars.density", "compact", save=False)
        self.win.sidebar.rebuild()
        pump(self.app)
        btn = self.win.sidebar._sections["library"].findChildren(QPushButton)[1]
        self.assertIn("2px 8px", btn.styleSheet())

    def test_atlas_sidebar_has_its_own_compact_padding(self) -> None:
        self.core.config.set("sidebars.density", "compact", save=False)
        self.win.sidebar.rebuild()
        pump(self.app)
        btn = self.win.sidebar._sections["library"].findChildren(QPushButton)[1]
        self.assertIn("3px 8px", btn.styleSheet())

    def test_sidebar_can_move_to_the_right(self) -> None:
        self.assertEqual(self.win.splitter.indexOf(self.win._left_panel), 0)
        self.core.config.set("sidebars.left_side", "right", save=False)
        self.win.apply_sidebar_side()
        pump(self.app)
        self.assertEqual(self.win.splitter.indexOf(self.win._left_panel), 2)
        self.core.config.set("sidebars.left_side", "left", save=False)
        self.win.apply_sidebar_side()
        pump(self.app)
        self.assertEqual(self.win.splitter.indexOf(self.win._left_panel), 0)

    def test_right_panel_tabs_can_be_hidden(self) -> None:
        self.core.config.set("sidebars.right_tabs", ["overview"], save=False)
        from nookfm.ui.inspector import InspectorSidebar

        fresh = InspectorSidebar(self.core, self.win)
        visible = [fresh.tabs.tabText(i) for i in range(fresh.tabs.count()) if fresh.tabs.isTabVisible(i)]
        self.assertEqual(visible, ["Overview"])

    def test_pinned_tab_stays_visible(self) -> None:
        self.core.config.set("sidebars.right_tabs", ["overview"], save=False)
        self.core.config.set("sidebars.right_pinned_tab", "history", save=False)
        from nookfm.ui.inspector import InspectorSidebar

        fresh = InspectorSidebar(self.core, self.win)
        visible = [fresh.tabs.tabText(i) for i in range(fresh.tabs.count()) if fresh.tabs.isTabVisible(i)]
        self.assertIn("History", visible)

    def test_reset_restores_defaults(self) -> None:
        self.core.config.set("sidebars.left_side", "right", save=False)
        self.core.config.set("sidebars.density", "compact", save=False)
        self.core.config.set("sidebars.section_titles", {"places": "X"}, save=False)
        _reset_sidebars(self.core)
        self.assertEqual(self.core.config.get("sidebars.left_side"), "left")
        self.assertEqual(self.core.config.get("sidebars.density"), "comfortable")
        self.assertEqual(self.core.config.get("sidebars.section_titles"), {})


if __name__ == "__main__":
    unittest.main()
