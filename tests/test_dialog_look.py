"""Dialogs take the Atlas look from the registry; Classic dialogs keep the theme."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, apply_dialog_look, set_part_style


class TestDialogLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-dlglook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Atlas Dark")
        self.dlg = QDialog()

    def tearDown(self) -> None:
        self.dlg.deleteLater()

    def test_atlas_dialog_gets_the_sheet(self) -> None:
        apply_dialog_look(self.core.config, self.dlg)
        sheet = self.dlg.styleSheet()
        self.assertIn("QDialog { background: #151514;", sheet)
        self.assertIn("QPushButton#PrimaryButton", sheet)

    def test_classic_dialog_is_left_to_the_theme(self) -> None:
        set_part_style(self.core.config, "dialogs", CLASSIC)
        apply_dialog_look(self.core.config, self.dlg)
        self.assertEqual(self.dlg.styleSheet(), "")

    def test_light_theme_gets_light_dialog(self) -> None:
        self.core.config.set("appearance.theme", "Atlas Light")
        apply_dialog_look(self.core.config, self.dlg)
        self.assertIn("#fbfbfa", self.dlg.styleSheet())

    def test_non_dialog_is_ignored(self) -> None:
        apply_dialog_look(self.core.config, object())


if __name__ == "__main__":
    unittest.main()
