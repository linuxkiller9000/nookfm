"""A folder that is deleted or moved while it is open: the pane moves to the nearest folder that exists."""

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.main_window import MainWindow


def pump(app, n=10):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


class TestVanished(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _win(self, root: Path, live: bool = True):
        core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
        core.config.set("files.live_refresh", live)
        win = MainWindow(core, start_path=root / "a" / "b")
        win.show()
        pump(self.app, 20)
        return win

    def test_deleted_folder_moves_to_nearest_existing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a" / "b").mkdir(parents=True)
            win = self._win(root)
            try:
                shutil.rmtree(root / "a" / "b")
                self.assertTrue(win._leave_vanished_folders())
                pump(self.app, 10)
                self.assertEqual(win.current_dir(), root / "a")
                self.assertFalse(win._leave_vanished_folders())
            finally:
                win.close()
                win.deleteLater()
                pump(self.app, 3)

    def test_setting_off_leaves_things_alone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a" / "b").mkdir(parents=True)
            win = self._win(root, live=False)
            try:
                shutil.rmtree(root / "a" / "b")
                self.assertFalse(win._leave_vanished_folders())
                self.assertEqual(win.current_dir(), root / "a" / "b")
            finally:
                win.close()
                win.deleteLater()
                pump(self.app, 3)


if __name__ == "__main__":
    unittest.main()
