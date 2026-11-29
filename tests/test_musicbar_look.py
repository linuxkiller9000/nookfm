"""The music bar takes its look from the registry and recolors its transport icons."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_part_style
from nookfm.ui.music_bar import MusicBar


class TestMusicBarLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-musiclook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.bar = MusicBar(self.core)

    def tearDown(self) -> None:
        self.bar.deleteLater()

    def test_atlas_bar_is_a_flat_strip_with_accent_fill(self) -> None:
        self.bar.apply_look(self.core.config)
        sheet = self.bar.styleSheet()
        self.assertIn("background: #151514", sheet)
        self.assertIn("background: #6f9bff; border-radius: 3px", sheet)

    def test_classic_bar_keeps_the_theme(self) -> None:
        set_part_style(self.core.config, "musicbar", ATLAS)
        self.bar.apply_look(self.core.config)
        set_part_style(self.core.config, "musicbar", CLASSIC)
        self.bar.apply_look(self.core.config)
        self.assertEqual(self.bar.styleSheet(), "")


if __name__ == "__main__":
    unittest.main()
