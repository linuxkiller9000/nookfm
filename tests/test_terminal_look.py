"""The terminal panel takes its look from the registry."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_part_style
from nookfm.ui.terminal_panel import TerminalPanel


class TestTerminalLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-termlook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.panel = TerminalPanel(self.core)

    def tearDown(self) -> None:
        self.panel.deleteLater()

    def test_atlas_panel_is_dark_with_an_accent_focus(self) -> None:
        self.panel.apply_look(self.core.config)
        sheet = self.panel.styleSheet()
        self.assertIn("background: #151514", sheet)
        self.assertIn("border: 1px solid #6f9bff", sheet)

    def test_classic_panel_keeps_the_theme(self) -> None:
        set_part_style(self.core.config, "terminal", ATLAS)
        self.panel.apply_look(self.core.config)
        set_part_style(self.core.config, "terminal", CLASSIC)
        self.panel.apply_look(self.core.config)
        self.assertEqual(self.panel.styleSheet(), "")


if __name__ == "__main__":
    unittest.main()
