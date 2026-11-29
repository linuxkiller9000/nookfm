"""The settings window takes the Hearth look from its own registry part."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, apply_settings_look, set_part_style


class TestSettingsLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-setlook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.win = QDialog()

    def tearDown(self) -> None:
        self.win.deleteLater()

    def test_atlas_window_gets_dialog_plus_settings_rules(self) -> None:
        apply_settings_look(self.core.config, self.win)
        sheet = self.win.styleSheet()
        self.assertIn("QDialog { background: #151514;", sheet)
        self.assertIn("QListWidget#SettingsNav", sheet)

    def test_window_marks_itself_so_the_dialog_hook_skips_it(self) -> None:
        apply_settings_look(self.core.config, self.win)
        self.assertTrue(self.win.property("_nookfm_dialog_look"))

    def test_classic_window_keeps_the_theme(self) -> None:
        set_part_style(self.core.config, "settings", CLASSIC)
        apply_settings_look(self.core.config, self.win)
        self.assertEqual(self.win.styleSheet(), "")


if __name__ == "__main__":
    unittest.main()
