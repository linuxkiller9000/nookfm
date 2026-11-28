"""Real file-flow sweep: copy, name clashes, move, trash and restore, rename."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.core.application import NookCoreApp


class TestFileFlows(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(tempfile.mkdtemp(prefix="nookfm-flow-"))
        cls.core = NookCoreApp(base_dir_override=cls.base / "state", load_plugins=False)

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="work-", dir=self.base))
        self.dest = self.work / "dest"
        self.dest.mkdir()

    def test_copy_carries_content(self) -> None:
        src = self.work / "a.txt"
        src.write_text("hello", encoding="utf-8")
        self.core.operations.copy_items([src], self.dest)
        self.assertEqual((self.dest / "a.txt").read_text(encoding="utf-8"), "hello")
        self.assertTrue(src.exists(), "copy must leave the original in place")

    def test_name_clash_makes_a_second_file_and_keeps_both(self) -> None:
        src = self.work / "a.txt"
        src.write_text("one", encoding="utf-8")
        self.core.operations.copy_items([src], self.dest)
        src.write_text("two", encoding="utf-8")
        self.core.operations.copy_items([src], self.dest)
        names = sorted(p.name for p in self.dest.iterdir())
        self.assertEqual(len(names), 2, f"expected two files, got {names}")
        contents = sorted(p.read_text(encoding="utf-8") for p in self.dest.iterdir())
        self.assertEqual(contents, ["one", "two"], "the clash must not lose either version")

    def test_move_removes_the_source(self) -> None:
        src = self.work / "b.txt"
        src.write_text("move", encoding="utf-8")
        self.core.operations.move_items([src], self.dest)
        self.assertFalse(src.exists())
        self.assertEqual((self.dest / "b.txt").read_text(encoding="utf-8"), "move")

    def test_trash_then_restore_round_trips(self) -> None:
        src = self.work / "trashme.txt"
        src.write_text("bye", encoding="utf-8")
        self.core.trash.move_to_trash(src)
        self.assertFalse(src.exists())
        items = list(self.core.trash.list_items())
        self.assertTrue(items, "the item should be listed in the trash")
        self.core.trash.restore(items[0])
        self.assertTrue(src.exists(), "restoring puts the file back where it was")

    def test_rename_changes_the_name_only(self) -> None:
        src = self.work / "old.txt"
        src.write_text("keep", encoding="utf-8")
        self.core.operations.rename(src, "new.txt")
        self.assertTrue((self.work / "new.txt").exists())
        self.assertEqual((self.work / "new.txt").read_text(encoding="utf-8"), "keep")

    def test_copy_a_folder_tree(self) -> None:
        src = self.work / "tree"
        (src / "nested").mkdir(parents=True)
        (src / "nested" / "deep.txt").write_text("deep", encoding="utf-8")
        self.core.operations.copy_items([src], self.dest)
        self.assertEqual((self.dest / "tree" / "nested" / "deep.txt").read_text(encoding="utf-8"), "deep")
