"""Hover chrome: status bar hides until the bottom edge is reached (opt-in)."""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.hover_chrome import HoverChrome, should_show
from nookfm.ui.main_window import MainWindow


class TestRule(unittest.TestCase):
    def test_reveal_only_near_bottom_edge(self) -> None:
        self.assertFalse(should_show(300, 0, 600, 28, True, False))
        self.assertTrue(should_show(597, 0, 600, 28, True, False))
        self.assertFalse(should_show(597, 0, 600, 28, False, False))

    def test_stays_while_over_bar_then_hides(self) -> None:
        self.assertTrue(should_show(580, 0, 600, 28, True, True))
        self.assertFalse(should_show(400, 0, 600, 28, True, True))


class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.core = NookCoreApp(base_dir_override=Path(tempfile.mkdtemp()) / "s", load_plugins=False)

    def test_setting_off_keeps_bar_and_on_hides_it(self) -> None:
        win = MainWindow(self.core, start_path=Path(tempfile.mkdtemp()))
        win.resize(900, 500)
        win.show()
        for _ in range(10):
            self.app.processEvents()
        self.assertTrue(win._status_bar.isVisible())
        self.core.config.set("design.hover_chrome", True)
        win._hover_chrome.apply()
        for _ in range(10):
            self.app.processEvents()
        self.assertFalse(win._status_bar.isVisible())
        self.core.config.set("design.hover_chrome", False)
        win._hover_chrome.apply()
        self.assertTrue(win._status_bar.isVisible())
        win.close()


if __name__ == "__main__":
    unittest.main()
