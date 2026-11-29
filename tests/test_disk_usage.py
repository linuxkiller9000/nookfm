"""Disk usage scan and dialog."""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.filesystem.diskusage import scan_folder, tree_size
from nookfm.ui.dialogs.diskusage import DiskUsageDialog, bar_text


class TestDiskUsage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.root = Path(tempfile.mkdtemp())
        (cls.root / "big").mkdir()
        (cls.root / "big" / "a.bin").write_bytes(b"x" * 5000)
        (cls.root / "big" / "sub").mkdir()
        (cls.root / "big" / "sub" / "b.bin").write_bytes(b"x" * 3000)
        (cls.root / "small.txt").write_bytes(b"x" * 100)
        os.symlink(cls.root / "big", cls.root / "link")

    def test_tree_size(self) -> None:
        self.assertEqual(tree_size(self.root / "big"), (8000, 2))

    def test_scan_sorted_and_symlink_not_followed(self) -> None:
        items = scan_folder(self.root)
        self.assertEqual([i.path.name for i in items], ["big", "small.txt", "link"])
        self.assertEqual(items[0].size, 8000)
        self.assertEqual(items[-1].size, 0)

    def test_cancel_stops(self) -> None:
        self.assertEqual(scan_folder(self.root, cancel=lambda: True), [])

    def test_bar(self) -> None:
        self.assertEqual(bar_text(0.5, 10).count("\u2588"), 5)
        self.assertEqual(len(bar_text(2.0, 10)), 10)

    def test_dialog_fills(self) -> None:
        dlg = DiskUsageDialog(self.root, lambda p: None, lambda ps: None)
        end = time.time() + 5
        while time.time() < end and dlg._tree.topLevelItemCount() == 0:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertEqual(dlg._tree.topLevelItemCount(), 3)
        self.assertEqual(dlg._tree.topLevelItem(0).text(0), "big/")
        dlg.close()


if __name__ == "__main__":
    unittest.main()
