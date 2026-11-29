"""The status bar takes its look from the registry and keeps its facts readable."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_part_style
from nookfm.ui.main_window import MainWindow


def pump(app, seconds: float = 0.4) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class TestStatusBarLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-sblook-"))
        self.work = self.base / "work"
        self.work.mkdir()
        (self.work / "a.txt").write_text("x")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.addCleanup(self.win.close)

    def test_atlas_status_bar_is_quiet_and_dark(self) -> None:
        self.assertEqual(self.win._status_bar.objectName(), "StatusBar")
        sheet = self.win._status_bar.styleSheet()
        self.assertIn("#151514", sheet)
        self.assertIn("border-top: 1px solid #2c2c2a", sheet)

    def test_classic_restores_the_old_frame(self) -> None:
        set_part_style(self.core.config, "statusbar", ATLAS)
        self.win._apply_statusbar_look()
        set_part_style(self.core.config, "statusbar", CLASSIC)
        self.win._apply_statusbar_look()
        self.assertEqual(self.win._status_bar.objectName(), "StatusBarFrame")
        self.assertEqual(self.win._status_bar.styleSheet(), "")

    def test_the_facts_stay_visible(self) -> None:
        self.assertIn("item", self.win._status_left.text())
        self.assertIn("Free space", self.win._status_right.text())


if __name__ == "__main__":
    unittest.main()
