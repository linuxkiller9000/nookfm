"""Replacing a folder must never delete the item being moved out of it."""

import tempfile
import unittest
from pathlib import Path

from nookfm.filesystem.operations import ConflictAction, FileOperationsService


class TestReplaceGuard(unittest.TestCase):
    def test_move_over_ancestor_refuses_and_keeps_data(self) -> None:
        d = Path(tempfile.mkdtemp())
        (d / "x" / "y" / "x").mkdir(parents=True)
        (d / "x" / "y" / "x" / "keep.txt").write_text("precious")
        ops = FileOperationsService(None)
        with self.assertRaises(ValueError):
            ops.move_items([d / "x" / "y" / "x"], d, conflict_action=ConflictAction.REPLACE)
        self.assertEqual((d / "x" / "y" / "x" / "keep.txt").read_text(), "precious")

    def test_resolver_choosing_replace_is_guarded_too(self) -> None:
        d = Path(tempfile.mkdtemp())
        (d / "x" / "y" / "x").mkdir(parents=True)
        (d / "x" / "y" / "x" / "keep.txt").write_text("precious")
        ops = FileOperationsService(None)
        with self.assertRaises(ValueError):
            ops.move_items([d / "x" / "y" / "x"], d, resolver=lambda s, t: ConflictAction.REPLACE)
        self.assertTrue((d / "x" / "y" / "x" / "keep.txt").exists())

    def test_normal_replace_still_works(self) -> None:
        d = Path(tempfile.mkdtemp())
        (d / "s" / "a").mkdir(parents=True)
        (d / "s" / "a" / "new").write_text("n")
        (d / "t" / "a").mkdir(parents=True)
        (d / "t" / "a" / "old").write_text("o")
        FileOperationsService(None).move_items([d / "s" / "a"], d / "t", conflict_action=ConflictAction.REPLACE)
        self.assertEqual(sorted(p.name for p in (d / "t" / "a").iterdir()), ["new"])


if __name__ == "__main__":
    unittest.main()


class TestCancelledCopyLeavesNoPartialFile(unittest.TestCase):
    def test_cancel_mid_file_removes_partial(self) -> None:
        from nookfm.filesystem import operations
        from nookfm.tasks.manager import TaskCancelledError

        d = Path(tempfile.mkdtemp())
        (d / "big.bin").write_bytes(b"x" * (operations.COPY_CHUNK_BYTES * 3))
        (d / "out").mkdir()

        class Ctx:
            n = 0

            def wait_if_paused(self):
                Ctx.n += 1
                if Ctx.n > 2:
                    raise TaskCancelledError("cancelled")

            def set_progress(self, *a):
                pass

        with self.assertRaises(TaskCancelledError):
            FileOperationsService(None).copy_items([d / "big.bin"], d / "out", ctx=Ctx())
        self.assertEqual(list((d / "out").iterdir()), [])
