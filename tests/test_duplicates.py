import tempfile
import unittest
from pathlib import Path

from nookfm.filesystem.duplicates import find_duplicates


class TestDuplicates(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="nookfm-dup-"))
        (self.root / "sub").mkdir()

    def w(self, rel: str, data: bytes) -> Path:
        p = self.root / rel
        p.write_bytes(data)
        return p

    def test_finds_identical_content_across_folders(self) -> None:
        a = self.w("a.bin", b"hello" * 100)
        b = self.w("sub/b.bin", b"hello" * 100)
        self.w("c.bin", b"hellO" * 100)  # same size, different content
        self.w("d.bin", b"short")
        groups = find_duplicates(self.root)
        self.assertEqual(len(groups), 1)
        self.assertEqual(set(groups[0].paths), {a, b})
        self.assertEqual(groups[0].wasted, 500)

    def test_same_head_different_tail_is_not_a_duplicate(self) -> None:
        big = b"x" * (70 * 1024)
        self.w("a.bin", big + b"A")
        self.w("b.bin", big + b"B")
        self.assertEqual(find_duplicates(self.root), [])

    def test_symlinks_and_empty_files_are_ignored(self) -> None:
        a = self.w("a.bin", b"data")
        (self.root / "link.bin").symlink_to(a)
        self.w("e1", b"")
        self.w("e2", b"")
        self.assertEqual(find_duplicates(self.root), [])

    def test_non_recursive_and_hidden(self) -> None:
        self.w("a.bin", b"same")
        self.w("sub/b.bin", b"same")
        self.w(".h.bin", b"same")
        self.assertEqual(find_duplicates(self.root, recursive=False), [])
        self.assertEqual(len(find_duplicates(self.root)[0].paths), 2)
        self.assertEqual(len(find_duplicates(self.root, include_hidden=True)[0].paths), 3)

    def test_cancel_returns_nothing(self) -> None:
        self.w("a.bin", b"same")
        self.w("b.bin", b"same")
        self.assertEqual(find_duplicates(self.root, cancel=lambda: True), [])


if __name__ == "__main__":
    unittest.main()


class TestDialog(unittest.TestCase):
    def test_dialog_lists_group_keeps_oldest_and_trashes_the_rest(self) -> None:
        import os
        import time

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from nookfm.ui.dialogs.duplicates import DuplicatesDialog

        app = QApplication.instance() or QApplication([])
        root = Path(tempfile.mkdtemp(prefix="nookfm-dupd-"))
        old = root / "old.txt"
        new = root / "new.txt"
        old.write_text("same")
        time.sleep(0.02)
        new.write_text("same")
        os.utime(old, (1000, 1000))
        got: list[list[Path]] = []
        dlg = DuplicatesDialog(root, got.append)
        end = time.time() + 5
        while time.time() < end and dlg._tree.topLevelItemCount() == 0:
            app.processEvents()
            time.sleep(0.01)
        self.assertEqual(dlg._tree.topLevelItemCount(), 1)
        self.assertEqual(dlg.ticked_paths(), [new])
        dlg._trash_ticked()
        self.assertEqual(got, [[new]])
        dlg.close()
