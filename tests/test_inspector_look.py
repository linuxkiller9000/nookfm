"""The right panel takes its look from the registry and matches the theme palette."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_part_style
from nookfm.ui.inspector import InspectorSidebar


class TestInspectorLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-insplook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.panel = InspectorSidebar(self.core)

    def tearDown(self) -> None:
        self.panel.cleanup()
        self.panel.deleteLater()

    def test_atlas_panel_is_dark_with_underlined_tabs(self) -> None:
        self.panel.apply_look(self.core.config)
        self.assertEqual(self.panel.objectName(), "Inspector")
        sheet = self.panel.styleSheet()
        self.assertIn("#181817", sheet)
        self.assertIn("border-bottom: 2px solid #6f9bff", sheet)

    def test_atlas_panel_follows_a_light_theme(self) -> None:
        self.core.config.set("appearance.theme", "Hearth Light")
        self.panel.apply_look(self.core.config)
        self.assertIn("#f4f3f1", self.panel.styleSheet())

    def test_classic_panel_restores_the_old_frame(self) -> None:
        set_part_style(self.core.config, "inspector", ATLAS)
        self.panel.apply_look(self.core.config)
        set_part_style(self.core.config, "inspector", CLASSIC)
        self.panel.apply_look(self.core.config)
        self.assertEqual(self.panel.objectName(), "InspectorPanel")
        self.assertEqual(self.panel.styleSheet(), "")


if __name__ == "__main__":
    unittest.main()
