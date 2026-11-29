"""Tests for the Thunar-style bulk rename dialog."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry
from nookfm.ui.dialogs.bulk_rename import BulkRenameDialog


def entry_for(path: Path) -> FileEntry:
    return FileEntry(
        name=path.name,
        path=path,
        is_dir=path.is_dir(),
        is_symlink=False,
        is_hidden=False,
        size=path.stat().st_size,
        modified=path.stat().st_mtime,
        created=path.stat().st_ctime,
        mode=0o644,
        mime_type="text/plain",
        category="document",
    )


class TestBulkRenameModes(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = []
        for name in ("alpha.txt", "beta.txt", "gamma.txt"):
            p = self.root / name
            p.write_text("x")
            self.paths.append(p)
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        self.entries = [entry_for(p) for p in self.paths]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _dialog(self) -> BulkRenameDialog:
        return BulkRenameDialog(self.core, self.entries)

    def _set_mode(self, dlg: BulkRenameDialog, key: str) -> None:
        for idx in range(dlg.mode_combo.count()):
            if dlg.mode_combo.itemData(idx) == key:
                dlg.mode_combo.setCurrentIndex(idx)
                return
        raise AssertionError(f"no mode {key}")

    def test_search_and_replace_previews_new_names(self) -> None:
        dlg = self._dialog()
        self._set_mode(dlg, "replace")
        dlg.find_edit.setText("a")
        dlg.replace_edit.setText("o")
        names = [row[1] for row in dlg.plan()]
        self.assertEqual(names, ["olpho.txt", "beto.txt", "gommo.txt"])

    def test_suffix_mode_keeps_the_extension(self) -> None:
        dlg = self._dialog()
        self._set_mode(dlg, "suffix")
        dlg.suffix_edit.setText("_final")
        self.assertEqual([r[1] for r in dlg.plan()], ["alpha_final.txt", "beta_final.txt", "gamma_final.txt"])

    def test_numbering_mode_pads_and_counts(self) -> None:
        dlg = self._dialog()
        self._set_mode(dlg, "number")
        dlg.number_base.setText("page")
        dlg.number_start.setValue(1)
        dlg.number_pad.setValue(2)
        self.assertEqual([r[1] for r in dlg.plan()], ["page 01.txt", "page 02.txt", "page 03.txt"])

    def test_case_mode_changes_case_only(self) -> None:
        dlg = self._dialog()
        self._set_mode(dlg, "case")
        for idx in range(dlg.case_combo.count()):
            if dlg.case_combo.itemData(idx) == "upper":
                dlg.case_combo.setCurrentIndex(idx)
        self.assertEqual([r[1] for r in dlg.plan()], ["ALPHA.txt", "BETA.txt", "GAMMA.txt"])

    def test_clash_is_flagged_and_blocks_that_row(self) -> None:
        (self.root / "taken.txt").write_text("x")
        dlg = self._dialog()
        self._set_mode(dlg, "replace")
        dlg.find_edit.setText("alpha")
        dlg.replace_edit.setText("taken")
        rows = dlg.plan()
        self.assertEqual(rows[0][2], "clash")

    def test_apply_renames_and_undo_brings_names_back(self) -> None:
        dlg = self._dialog()
        self._set_mode(dlg, "suffix")
        dlg.suffix_edit.setText("_v2")
        dlg._apply()
        self.assertEqual(dlg.renamed, 3)
        self.assertTrue((self.root / "alpha_v2.txt").exists())
        self.assertTrue(self.core.undo.can_undo())
        for _ in range(3):
            self.core.undo.undo()
        self.assertTrue((self.root / "alpha.txt").exists())
        self.assertFalse((self.root / "alpha_v2.txt").exists())


class TestRenameSelectionRouting(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_two_selected_files_open_the_bulk_dialog(self) -> None:
        from unittest import mock

        from nookfm.ui.main_window import MainWindow

        for name in ("one.txt", "two.txt"):
            (self.root / name).write_text("x")
        core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        win = MainWindow(core, start_path=self.root)
        try:
            win.show()
            for _ in range(20):
                self.app.processEvents()
                time.sleep(0.01)
            model = win.file_area().model
            entries = [model.entry_at(r) for r in range(model.rowCount())]
            with mock.patch.object(win, "batch_rename") as bulk, mock.patch.object(win, "rename_entry") as inline:
                with mock.patch.object(win.file_area(), "selected_entries", return_value=entries):
                    win.rename_selection()
            self.assertTrue(bulk.called)
            self.assertFalse(inline.called)
        finally:
            win.close()
            win.deleteLater()
            self.app.processEvents()
