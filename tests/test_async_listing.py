"""Tests for background directory listing (no frozen window on big folders)."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.async_scan import DirectoryScanner


def pump(app: QApplication, seconds: float = 3.0, until=None) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.005)
    return until() if until is not None else True


class TestDirectoryScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.folder = self.root / "files"
        self.folder.mkdir()
        for i in range(5):
            (self.folder / f"f{i}.txt").write_text("x", encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        self.scanner = DirectoryScanner(self.core.browser)

    def tearDown(self) -> None:
        self.scanner.shutdown()
        self._tmp.cleanup()

    def test_scan_returns_entries_through_a_signal(self) -> None:
        got: list[tuple[str, str, int]] = []
        self.scanner.finished.connect(lambda key, path, entries: got.append((key, path, len(entries))))

        self.scanner.submit("primary", self.folder, sort_by="name", ascending=True)

        self.assertTrue(pump(self.app, 5.0, until=lambda: bool(got)), "scan never reported back")
        self.assertEqual(got[0][0], "primary")
        self.assertEqual(got[0][1], str(self.folder))
        self.assertEqual(got[0][2], 5)

    def test_failed_scan_reports_instead_of_crashing(self) -> None:
        errors: list[tuple[str, str]] = []
        self.scanner.failed.connect(lambda key, path, msg: errors.append((key, msg)))

        self.scanner.submit("primary", self.root / "does-not-exist")

        self.assertTrue(pump(self.app, 5.0, until=lambda: bool(errors)), "missing folder never reported")
        self.assertEqual(errors[0][0], "primary")
        self.assertTrue(errors[0][1])

    def test_window_stays_responsive_while_a_big_folder_loads(self) -> None:
        from nookfm.ui.main_window import MainWindow

        big = self.root / "big"
        big.mkdir()
        for i in range(1500):
            (big / f"file{i:04d}.txt").write_text("x", encoding="utf-8")

        win = MainWindow(self.core, start_path=self.folder)
        win.show()
        pump(self.app, 2.0, until=lambda: win.file_area().model.rowCount() > 0)

        ticks = {"n": 0}
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.__setitem__("n", ticks["n"] + 1))
        timer.start(10)

        win.navigate_to(big)
        self.assertTrue(pump(self.app, 8.0, until=lambda: win.file_area().model.rowCount() == 1500))
        timer.stop()

        self.assertEqual(win.file_area().model.rowCount(), 1500)
        self.assertGreater(ticks["n"], 0, "the event loop was blocked while listing the folder")

        win.close()
        pump(self.app, 0.5)


if __name__ == "__main__":
    unittest.main()
