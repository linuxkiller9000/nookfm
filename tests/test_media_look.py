"""The inline media player takes its look from the registry."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_part_style
from nookfm.ui.media_player import SideViewMediaPlayer


class TestMediaLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-medialook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.player = SideViewMediaPlayer(compact=True)

    def tearDown(self) -> None:
        self.player.deleteLater()

    def test_atlas_card_is_dark_with_an_accent_fill(self) -> None:
        self.player.apply_look(self.core.config)
        sheet = self.player.styleSheet()
        self.assertIn("#1c1c1b", sheet)
        self.assertIn("background: #6f9bff", sheet)

    def test_classic_card_keeps_the_theme(self) -> None:
        set_part_style(self.core.config, "media", ATLAS)
        self.player.apply_look(self.core.config)
        set_part_style(self.core.config, "media", CLASSIC)
        self.player.apply_look(self.core.config)
        self.assertEqual(self.player.styleSheet(), "")


if __name__ == "__main__":
    unittest.main()
