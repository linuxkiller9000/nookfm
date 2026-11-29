"""Group by: headers in the detailed list, buckets, selection and settings."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.main_window import MainWindow


def pump(app, seconds: float = 0.6) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class GroupByCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-group-"))
        self.work = self.base / "work"
        self.work.mkdir()
        (self.work / "pic.png").write_bytes(b"x" * 10)
        (self.work / "clip.mp4").write_bytes(b"x" * 10)
        (self.work / "notes.txt").write_text("x")
        (self.work / "song.mp3").write_bytes(b"x" * 10)
        (self.work / "sub").mkdir()
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.win.set_view_mode("detailed")
        pump(self.app)

    def headers(self) -> list[str]:
        model = self.win.file_area().model
        return [model._rows[r] for r in range(model.rowCount()) if model.is_group_header(r)]

    def test_group_by_type_puts_folders_first(self) -> None:
        self.win.file_area().set_group_by("type")
        pump(self.app)
        heads = self.headers()
        self.assertEqual(heads[0], "Folders")
        self.assertIn("Images", heads)
        self.assertIn("Videos", heads)
        self.assertIn("Audio", heads)

    def test_header_rows_are_not_selectable(self) -> None:
        self.win.file_area().set_group_by("type")
        pump(self.app)
        model = self.win.file_area().model
        header_row = next(r for r in range(model.rowCount()) if model.is_group_header(r))
        flags = model.flags(model.index(header_row, 0))
        self.assertFalse(bool(flags & Qt.ItemFlag.ItemIsSelectable))
        self.assertIsNone(model.entry_at(header_row))

    def test_group_by_size_and_name(self) -> None:
        area = self.win.file_area()
        area.set_group_by("size")
        pump(self.app)
        self.assertIn("Folders", self.headers())
        area.set_group_by("name")
        pump(self.app)
        self.assertIn("N", self.headers())

    def test_none_gives_a_flat_list(self) -> None:
        area = self.win.file_area()
        area.set_group_by("type")
        pump(self.app)
        area.set_group_by("none")
        pump(self.app)
        self.assertEqual(self.headers(), [])
        self.assertEqual(area.model.rowCount(), len(area.model.entries()))

    def test_selection_still_works_with_headers(self) -> None:
        area = self.win.file_area()
        area.set_group_by("type")
        pump(self.app)
        model = area.model
        row = next(r for r in range(model.rowCount()) if not model.is_group_header(r))
        entry = model.entry_at(row)
        self.assertIsNotNone(entry)
        from PySide6.QtCore import QItemSelectionModel

        area._detail_view.selectionModel().select(
            model.index(row, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect
        )
        pump(self.app, 0.2)
        self.assertEqual([e.name for e in area.selected_entries()], [entry.name])

    def test_choice_is_remembered_and_other_views_are_flat(self) -> None:
        area = self.win.file_area()
        self.win.set_group_by("date")
        pump(self.app)
        self.assertEqual(self.core.config.get("files.group_by"), "date")
        self.win.set_view_mode("grid")
        pump(self.app)
        self.assertEqual(area.model.group_by(), "")
        self.win.set_view_mode("detailed")
        pump(self.app)
        self.assertEqual(area.model.group_by(), "date")


if __name__ == "__main__":
    unittest.main()
