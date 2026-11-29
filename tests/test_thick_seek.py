"""The music bar seek slider can be made thicker (opt-in)."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.music_bar import MusicBar


class TestThickSeek(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.core = NookCoreApp(base_dir_override=Path(tempfile.mkdtemp()) / "s", load_plugins=False)

    def test_toggle(self) -> None:
        bar = MusicBar(self.core)
        for value, expected in ((False, False), (True, True), (False, False)):
            self.core.config.set("design.thick_seek", value)
            bar.apply_look(self.core.config)
            self.assertEqual("height: 12px" in bar.styleSheet(), expected)


if __name__ == "__main__":
    unittest.main()
