"""Layout editor milestone 2: top-bar groups and sidebar sections reorder, and persist."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.toolbar import NookToolbar


class TestTopbarOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-order-"))
        self.bar = NookToolbar()

    def tearDown(self) -> None:
        self.bar.deleteLater()

    def test_default_order(self) -> None:
        self.assertEqual(self.bar.current_order(), ["nav_buttons", "location_bar", "view_switcher", "inspector", "search"])

    def test_apply_order_moves_groups(self) -> None:
        self.bar.apply_order(["search", "view_switcher", "nav_buttons", "location_bar", "inspector"])
        self.assertEqual(self.bar.current_order(), ["search", "view_switcher", "nav_buttons", "location_bar", "inspector"])
        lay = self.bar._toolbar_layout
        self.assertLess(lay.indexOf(self.bar.btn_search), lay.indexOf(self.bar.btn_back))

    def test_apply_order_ignores_unknown_and_keeps_missing(self) -> None:
        self.bar.apply_order(["search", "nonsense"])
        self.assertEqual(self.bar.current_order(), ["search", "nav_buttons", "location_bar", "view_switcher", "inspector"])

    def test_move_group_before_emits_order(self) -> None:
        seen: list[list[str]] = []
        self.bar.topbar_order_changed.connect(lambda order: seen.append(order))
        self.bar._move_group_before("search", "nav_buttons")
        self.assertEqual(seen, [["search", "nav_buttons", "location_bar", "view_switcher", "inspector"]])
        self.assertEqual(self.bar.current_order()[0], "search")

    def test_location_bar_keeps_its_stretch(self) -> None:
        self.bar.apply_order(["location_bar", "nav_buttons", "view_switcher", "inspector", "search"])
        lay = self.bar._toolbar_layout
        idx = lay.indexOf(self.bar._loc_stack)
        self.assertGreaterEqual(idx, 0)
        self.assertEqual(lay.stretch(idx), 1)


class TestSidebarReorder(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-sect-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("sidebars.visible_sections", ["places", "library", "tags", "bookmarks"], save=False)
        from nookfm.ui.navigation_sidebar import NavigationSidebar

        self.side = NavigationSidebar(self.core)

    def tearDown(self) -> None:
        self.side.cleanup()
        self.side.deleteLater()

    def test_move_section_before_persists_order(self) -> None:
        before = list(self.side._sections.keys())
        self.side.move_section_before("tags", "places")
        order = list(self.side._sections.keys())
        self.assertEqual(order[0], "tags")
        self.assertNotEqual(order, before)
        saved = self.core.config.get("sidebars.section_order", [])
        self.assertEqual(saved[0], "tags")

    def test_move_unknown_section_is_a_noop(self) -> None:
        before = list(self.side._sections.keys())
        self.side.move_section_before("places", "places")
        self.side.move_section_before("missing", "places")
        self.assertEqual(list(self.side._sections.keys()), before)

    def test_edit_mode_makes_headers_droppable(self) -> None:
        self.side.set_layout_editing(True)
        header = self.side._sections["places"].header_btn
        self.assertTrue(header.acceptDrops())
        self.side.set_layout_editing(False)
        self.assertFalse(header.acceptDrops())

    def test_rebuild_keeps_edit_filters(self) -> None:
        self.side.set_layout_editing(True)
        self.side.rebuild()
        self.assertTrue(self.side._sections["places"].header_btn.acceptDrops())


if __name__ == "__main__":
    unittest.main()
