"""Batch rename with overlapping names, and trashing very long names."""

import tempfile
import unittest
from pathlib import Path

from nookfm.filesystem.operations import FileOperationsService
from nookfm.filesystem.trash import TrashService


class TestBatchRename(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.trash = TrashService(trash_root=self.root / "trash")
        self.ops = FileOperationsService(self.trash)

    def test_shift_down_collides_with_a_selected_file(self) -> None:
        for n in ("img_1.txt", "img_2.txt", "img_3.txt"):
            (self.root / n).write_text(n)
        (self.root / "img_1.txt").unlink()
        # img_2 -> img_1 and img_3 -> img_2 : each target is a file that is itself being renamed
        targets = [self.root / "img_2.txt", self.root / "img_3.txt"]
        res = self.ops.batch_rename(targets, find_text="_2", replace_text="_1")
        self.assertEqual(res[0][1].name, "img_1.txt")
        self.assertEqual((self.root / "img_1.txt").read_text(), "img_2.txt")

    def test_duplicate_targets_refused_and_nothing_changes(self) -> None:
        (self.root / "a1.txt").write_text("one")
        (self.root / "b1.txt").write_text("two")
        with self.assertRaises(FileExistsError):
            self.ops.batch_rename([self.root / "a1.txt", self.root / "b1.txt"], find_text="a1", replace_text="b1")
        self.assertEqual((self.root / "a1.txt").read_text(), "one")
        self.assertEqual((self.root / "b1.txt").read_text(), "two")

    def test_real_collision_still_refused_and_nothing_changes(self) -> None:
        (self.root / "x.txt").write_text("x")
        (self.root / "y.txt").write_text("y")
        (self.root / "z.txt").write_text("keep")
        with self.assertRaises(FileExistsError):
            self.ops.batch_rename([self.root / "x.txt"], find_text="x", replace_text="z")
        self.assertEqual((self.root / "z.txt").read_text(), "keep")
        self.assertTrue((self.root / "x.txt").exists())

    def test_no_temp_files_left(self) -> None:
        for n in ("p1.txt", "p2.txt"):
            (self.root / n).write_text(n)
        self.ops.batch_rename([self.root / "p1.txt", self.root / "p2.txt"], prefix="n_")
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.is_file()), ["n_p1.txt", "n_p2.txt"])


class TestLongTrash(unittest.TestCase):
    def test_trash_and_restore_a_250_char_name(self) -> None:
        root = Path(tempfile.mkdtemp())
        trash = TrashService(trash_root=root / "trash")
        name = "a" * 250 + ".txt"
        f = root / name
        f.write_text("x")
        item = trash.move_to_trash(f)
        self.assertFalse(f.exists())
        self.assertLessEqual(len(item.trash_file.name.encode()) + len(".trashinfo"), 255)
        trash.restore(item)
        self.assertTrue(f.exists())


if __name__ == "__main__":
    unittest.main()
