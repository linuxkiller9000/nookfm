"""Replace sends the old item to Trash, and Undo brings it back."""

import tempfile
import unittest
from pathlib import Path

from nookfm.core.undo import CopyAction, MoveAction, ReplaceUndo, UndoStack
from nookfm.filesystem.operations import ConflictAction, FileOperationsService
from nookfm.filesystem.trash import TrashService


class TestReplaceToTrash(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.trash = TrashService(trash_root=self.root / "trash")
        self.ops = FileOperationsService(self.trash)
        (self.root / "src").mkdir()
        (self.root / "dst").mkdir()
        (self.root / "src" / "n.txt").write_text("new")
        (self.root / "dst" / "n.txt").write_text("old")

    def test_copy_replace_then_undo_restores_old_file(self) -> None:
        replaced: list = []
        out = self.ops.copy_items([self.root / "src" / "n.txt"], self.root / "dst",
                                  conflict_action=ConflictAction.REPLACE, replaced_out=replaced)
        self.assertEqual((self.root / "dst" / "n.txt").read_text(), "new")
        self.assertEqual(len(replaced), 1)
        stack = UndoStack(self.trash)
        stack.push(ReplaceUndo(CopyAction(out), replaced))
        worked, _ = stack.undo()
        self.assertTrue(worked)
        self.assertEqual((self.root / "dst" / "n.txt").read_text(), "old")
        self.assertEqual((self.root / "src" / "n.txt").read_text(), "new")

    def test_move_replace_then_undo_restores_both(self) -> None:
        replaced: list = []
        pairs: list = []
        self.ops.move_items([self.root / "src" / "n.txt"], self.root / "dst",
                            conflict_action=ConflictAction.REPLACE, pairs_out=pairs, replaced_out=replaced)
        self.assertFalse((self.root / "src" / "n.txt").exists())
        stack = UndoStack(self.trash)
        stack.push(ReplaceUndo(MoveAction(pairs), replaced))
        self.assertTrue(stack.undo()[0])
        self.assertEqual((self.root / "src" / "n.txt").read_text(), "new")
        self.assertEqual((self.root / "dst" / "n.txt").read_text(), "old")

    def test_without_bucket_old_item_is_deleted_not_trashed(self) -> None:
        self.ops.copy_items([self.root / "src" / "n.txt"], self.root / "dst", conflict_action=ConflictAction.REPLACE)
        self.assertEqual(self.trash.list_items(), [])

    def test_folder_replace_on_move_goes_to_trash(self) -> None:
        (self.root / "s2" / "a").mkdir(parents=True)
        (self.root / "s2" / "a" / "new").write_text("n")
        (self.root / "d2" / "a").mkdir(parents=True)
        (self.root / "d2" / "a" / "old").write_text("o")
        replaced: list = []
        pairs: list = []
        self.ops.move_items([self.root / "s2" / "a"], self.root / "d2", conflict_action=ConflictAction.REPLACE,
                            pairs_out=pairs, replaced_out=replaced)
        stack = UndoStack(self.trash)
        stack.push(ReplaceUndo(MoveAction(pairs), replaced))
        self.assertTrue(stack.undo()[0])
        self.assertEqual(sorted(p.name for p in (self.root / "d2" / "a").iterdir()), ["old"])
        self.assertEqual(sorted(p.name for p in (self.root / "s2" / "a").iterdir()), ["new"])


if __name__ == "__main__":
    unittest.main()
