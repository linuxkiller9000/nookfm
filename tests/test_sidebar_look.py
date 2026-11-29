"""The sidebar takes its look from the registry and stays legible on both palettes."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_all_parts, set_part_style
from nookfm.ui.navigation_sidebar import NavigationSidebar


class TestSidebarLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-sidebarlook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.side = NavigationSidebar(self.core)

    def tearDown(self) -> None:
        self.side.cleanup()
        self.side.deleteLater()

    def test_atlas_sidebar_is_dark_by_default(self) -> None:
        self.side.apply_look(self.core.config)
        self.assertEqual(self.side.objectName(), "Sidebar")
        sheet = self.side.styleSheet()
        self.assertIn("#181817", sheet)
        self.assertNotIn("#f4f3f1", sheet)

    def test_atlas_sidebar_follows_a_light_theme(self) -> None:
        self.core.config.set("appearance.theme", "Hearth Light")
        self.side.apply_look(self.core.config)
        self.assertIn("#f4f3f1", self.side.styleSheet())

    def test_classic_sidebar_restores_the_old_panel(self) -> None:
        set_all_parts(self.core.config, ATLAS)
        self.side.apply_look(self.core.config)
        set_part_style(self.core.config, "sidebar", CLASSIC)
        self.side.apply_look(self.core.config)
        self.assertEqual(self.side.objectName(), "SidebarPanel")
        self.assertEqual(self.side.styleSheet(), "")
        self.assertEqual(self.side.minimumWidth(), 160)

    def test_rows_are_taller_in_atlas(self) -> None:
        self.side.apply_look(self.core.config)
        buttons = [b for b in self.side.findChildren(QPushButton) if b.objectName() == "GhostButton"]
        self.assertTrue(buttons)
        self.assertIn("6px 10px", buttons[0].styleSheet())
        set_part_style(self.core.config, "sidebar", CLASSIC)
        self.side.apply_look(self.core.config)
        self.assertIn("4px 8px", buttons[0].styleSheet())

    def test_rebuild_keeps_the_look(self) -> None:
        self.side.rebuild()
        self.assertEqual(self.side.objectName(), "Sidebar")


if __name__ == "__main__":
    unittest.main()
