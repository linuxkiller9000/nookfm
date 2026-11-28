"""Bulk toolkit: selection summary, tag merging, archive naming, convert targets, and the dialog tabs."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import tags as tags_mod
from nookfm.filesystem.bulk_toolkit import (
    archive_name,
    archive_stem,
    conversion_targets,
    human_extension_list,
    merge_tags,
    suggested_formats,
    summarize_selection,
)
from nookfm.filesystem.tags import STAR_TAG


class SummaryCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-bulk-"))
        (self.dir / "a.png").write_bytes(b"x" * 100)
        (self.dir / "b.png").write_bytes(b"x" * 200)
        (self.dir / "c.mp4").write_bytes(b"x" * 300)
        (self.dir / "sub").mkdir()

    def test_counts_files_folders_and_size(self) -> None:
        summary = summarize_selection([self.dir / "a.png", self.dir / "b.png", self.dir / "sub"])
        self.assertEqual(summary.files, 2)
        self.assertEqual(summary.folders, 1)
        self.assertEqual(summary.count, 3)
        self.assertEqual(summary.total_bytes, 300)
        self.assertEqual(summary.by_extension.get("png"), 2)

    def test_size_label_is_readable(self) -> None:
        summary = summarize_selection([self.dir / "a.png"])
        self.assertIn("B", summary.size_label)

    def test_extension_list_puts_common_first(self) -> None:
        summary = summarize_selection([self.dir / "a.png", self.dir / "b.png", self.dir / "c.mp4"])
        self.assertTrue(human_extension_list(summary).startswith("png"))

    def test_missing_paths_are_skipped(self) -> None:
        summary = summarize_selection([self.dir / "gone.txt"])
        self.assertEqual(summary.count, 0)


class TagsCase(unittest.TestCase):
    def test_add_and_remove(self) -> None:
        self.assertEqual(merge_tags(["old"], add=["new"]), ["old", "new"])
        self.assertEqual(merge_tags(["old", "new"], remove=["old"]), ["new"])

    def test_adding_twice_does_not_duplicate(self) -> None:
        self.assertEqual(merge_tags(["a"], add=["a"]), ["a"])

    def test_star_is_a_flag_tag(self) -> None:
        self.assertEqual(merge_tags([], star=True), [STAR_TAG])
        self.assertEqual(merge_tags([STAR_TAG, "x"], star=False), ["x"])

    def test_blank_tags_are_ignored(self) -> None:
        self.assertEqual(merge_tags([], add=["  "]), [])


class ArchiveCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-arch-"))
        (self.dir / "one.txt").write_text("x", encoding="utf-8")
        (self.dir / "two.txt").write_text("x", encoding="utf-8")

    def test_single_item_uses_its_name(self) -> None:
        self.assertEqual(archive_stem([self.dir / "one.txt"]), "one")

    def test_many_items_use_the_folder_and_count(self) -> None:
        stem = archive_stem([self.dir / "one.txt", self.dir / "two.txt"])
        self.assertIn("2-items", stem)

    def test_archive_name_avoids_overwriting(self) -> None:
        first = archive_name([self.dir / "one.txt"], "zip")
        first.write_text("x", encoding="utf-8")
        second = archive_name([self.dir / "one.txt"], "zip")
        self.assertNotEqual(first, second)
        self.assertTrue(second.name.endswith("-2.zip"))


class ConvertCase(unittest.TestCase):
    def test_targets_split_supported_and_blocked(self) -> None:
        files = [Path("/x/a.png"), Path("/x/b.mp4"), Path("/x/folder")]
        ok, blocked = conversion_targets(files, "jpg")
        self.assertEqual([p.name for p in ok], ["a.png", "b.mp4"])
        self.assertEqual([p.name for p in blocked], ["folder"])

    def test_same_format_is_blocked(self) -> None:
        ok, blocked = conversion_targets([Path("/x/a.png")], "png")
        self.assertEqual(ok, [])
        self.assertEqual(len(blocked), 1)

    def test_suggested_formats_follow_the_selection(self) -> None:
        self.assertEqual(suggested_formats([Path("/x/a.mp4")])[0], "mp4")
        self.assertEqual(suggested_formats([Path("/x/a.png")])[0], "png")


class ToolkitDialogCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-bulkui-"))
        self.work = self.base / "work"
        self.work.mkdir(parents=True)
        for name in ("one.txt", "two.txt", "three.txt"):
            (self.work / name).write_text("x" * 10, encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        from nookfm.ui.dialogs.batch_actions import BatchActionsDialog

        self.paths = [self.work / n for n in ("one.txt", "two.txt", "three.txt")]
        self.dlg = BatchActionsDialog(self.core, self.paths, self.work)

    def test_all_seven_tabs_exist(self) -> None:
        titles = [self.dlg._tabs.tabText(i) for i in range(self.dlg._tabs.count())]
        for expected in ("Rename", "Move", "Copy", "Tags", "Archive", "Convert"):
            self.assertIn(expected, titles)

    def test_bulk_tagging_writes_tags(self) -> None:
        self.dlg.tag_edit.setText("invoice")
        self.dlg.tag_action_combo.setCurrentIndex(0)
        self.dlg._run_bulk_tags()
        for path in self.paths:
            self.assertIn("invoice", tags_mod.get_tags(path, self.core.config))

    def test_bulk_unstar_removes_the_star(self) -> None:
        for path in self.paths:
            tags_mod.set_tags(path, self.core.config, [STAR_TAG])
        self.dlg.star_combo.setCurrentIndex(2)  # unstar
        self.dlg._run_bulk_tags()
        for path in self.paths:
            self.assertNotIn(STAR_TAG, tags_mod.get_tags(path, self.core.config))

    def test_archive_tab_names_the_file_and_creates_it(self) -> None:
        self.dlg._tabs.setCurrentIndex(self.dlg.TAB_ARCHIVE)
        self.dlg._archive_refresh()
        self.assertTrue(self.dlg.archive_path_edit.text().endswith(".zip"))
        self.dlg._run_bulk_archive()
        made = Path(self.dlg.archive_path_edit.text())
        self.assertTrue(made.exists())
        self.assertGreater(made.stat().st_size, 0)

    def test_convert_tab_reports_what_it_can_do(self) -> None:
        self.dlg._tabs.setCurrentIndex(self.dlg.TAB_CONVERT)
        self.dlg._convert_refresh()
        self.assertIn("can become", self.dlg.convert_summary_lbl.text())


if __name__ == "__main__":
    unittest.main()
