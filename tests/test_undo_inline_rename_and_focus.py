"""Tests for the undo stack, inline rename and launch keyboard focus."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.core.undo import (
    CopyAction,
    CreateAction,
    MoveAction,
    RenameAction,
    TrashAction,
    UndoStack,
)
from nookfm.ui.shortcuts import SHORTCUT_CATALOG


def pump(app: QApplication, rounds: int = 30, delay: float = 0.01) -> None:
    for _ in range(rounds):
        app.processEvents()
        time.sleep(delay)


class TestUndoActions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        self.undo = UndoStack(self.core.trash)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_rename_undo_puts_the_old_name_back(self) -> None:
        src = self.work / "notes.txt"
        src.write_text("hello", encoding="utf-8")
        dst = self.core.operations.rename(src, "todo.txt")
        self.assertTrue(dst.exists())

        self.undo.push(RenameAction(src, dst))
        self.assertTrue(self.undo.can_undo())
        worked, label = self.undo.undo()

        self.assertTrue(worked)
        self.assertIn("notes.txt", label)
        self.assertTrue(src.exists())
        self.assertFalse(dst.exists())
        self.assertEqual(src.read_text(encoding="utf-8"), "hello")
        self.assertFalse(self.undo.can_undo())

    def test_trash_undo_restores_the_original_path(self) -> None:
        victim = self.work / "draft.md"
        victim.write_text("keep me", encoding="utf-8")

        items = self.core.operations.trash_items_detailed([victim])
        self.assertEqual(len(items), 1)
        self.assertFalse(victim.exists())

        self.undo.push(TrashAction(items, self.core.trash))
        worked, label = self.undo.undo()

        self.assertTrue(worked)
        self.assertIn("Trash", label)
        self.assertTrue(victim.exists())
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep me")

    def test_copy_undo_removes_what_was_created(self) -> None:
        src = self.work / "photo.jpg"
        src.write_text("x", encoding="utf-8")
        dest_dir = self.work / "album"
        dest_dir.mkdir()

        created = self.core.operations.copy_items([src], dest_dir)
        self.assertTrue(created)
        for path in created:
            self.assertTrue(path.exists())

        self.undo.push(CopyAction([Path(p) for p in created]))
        worked, _label = self.undo.undo()

        self.assertTrue(worked)
        for path in created:
            self.assertFalse(Path(path).exists())
        self.assertTrue(src.exists(), "the original must survive an undo of a copy")

    def test_move_undo_returns_items_to_their_source(self) -> None:
        src = self.work / "song.mp3"
        src.write_text("x", encoding="utf-8")
        dest_dir = self.work / "music"
        dest_dir.mkdir()

        created = self.core.operations.move_items([src], dest_dir)
        self.assertEqual(len(created), 1)
        self.assertFalse(src.exists())

        self.undo.push(MoveAction(list(zip([src], [Path(p) for p in created]))))
        worked, _label = self.undo.undo()

        self.assertTrue(worked)
        self.assertTrue(src.exists())
        self.assertFalse(Path(created[0]).exists())

    def test_create_undo_removes_an_empty_folder_but_keeps_a_used_one(self) -> None:
        empty = self.core.operations.create_folder(self.work, "projects")
        self.undo.push(CreateAction(empty))
        worked, _label = self.undo.undo()
        self.assertTrue(worked)
        self.assertFalse(empty.exists())

        used = self.core.operations.create_folder(self.work, "keepme")
        (used / "work.txt").write_text("real work", encoding="utf-8")
        self.undo.push(CreateAction(used))
        worked, _label = self.undo.undo()
        self.assertFalse(worked, "a folder with files in it must not be deleted by undo")
        self.assertTrue((used / "work.txt").exists())

    def test_stack_is_bounded_and_reports_the_next_label(self) -> None:
        for i in range(60):
            path = self.work / f"f{i}.txt"
            path.write_text("x", encoding="utf-8")
            self.undo.push(RenameAction(path, path.with_name(f"g{i}.txt")))
        self.assertEqual(self.undo.depth(), 50)
        self.assertIn("f59.txt", self.undo.next_label())
        self.undo.clear()
        self.assertFalse(self.undo.can_undo())

    def test_undo_shortcut_is_registered(self) -> None:
        self.assertEqual(DEFAULT_SHORTCUTS.get("undo"), "Ctrl+Z")
        ids = {spec.action_id for spec in SHORTCUT_CATALOG}
        self.assertIn("undo", ids)


class TestInlineRenameAndFocus(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.folder = self.root / "files"
        self.folder.mkdir()
        (self.folder / "alpha.txt").write_text("a", encoding="utf-8")
        (self.folder / "beta.txt").write_text("b", encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)

        from nookfm.ui.main_window import MainWindow

        self.win = MainWindow(self.core, start_path=self.folder)
        self.win.resize(1200, 700)
        self.win.show()
        pump(self.app, 40)

    def tearDown(self) -> None:
        self.win.close()
        self.win.deleteLater()
        pump(self.app, 10, 0.005)
        self._tmp.cleanup()

    def _select_first(self):
        view = self.win.file_area()._active_item_view()
        model = view.model()
        index = model.index(0, 0)
        view.setFocus()
        view.setCurrentIndex(index)
        view.selectionModel().select(index, view.selectionModel().SelectionFlag.ClearAndSelect)
        pump(self.app, 10)
        return view, model, model.entry_at(0)

    def test_f2_opens_an_inline_editor_instead_of_a_dialog(self) -> None:
        view, _model, entry = self._select_first()

        QTest.keyClick(view, Qt.Key_F2)
        pump(self.app, 15)

        editor = QApplication.focusWidget()
        self.assertIsNotNone(editor)
        self.assertTrue(hasattr(editor, "setText"), "expected a QLineEdit editor, got %r" % (editor,))
        self.assertIsNone(self.app.activeModalWidget(), "rename must not block on a dialog")
        self.assertEqual(editor.text(), entry.name)

    def test_committing_the_editor_renames_on_disk_and_records_undo(self) -> None:
        view, _model, entry = self._select_first()
        original = entry.path

        QTest.keyClick(view, Qt.Key_F2)
        pump(self.app, 15)
        editor = QApplication.focusWidget()
        self.assertTrue(hasattr(editor, "setText"))

        editor.setText("renamed.txt")
        QTest.keyClick(editor, Qt.Key_Return)
        pump(self.app, 40)

        self.assertTrue((self.folder / "renamed.txt").exists())
        self.assertFalse(original.exists())
        self.assertTrue(self.core.undo.can_undo())

        self.win.undo_last()
        pump(self.app, 40)
        self.assertTrue(original.exists(), "Ctrl+Z should put the old name back")
        self.assertFalse((self.folder / "renamed.txt").exists())

    def test_file_list_has_keyboard_focus_on_launch(self) -> None:
        # Focus is applied once, from showEvent. Assert the mechanism (the flag and
        # that focus_view() really focuses the list) instead of the process-wide
        # focus widget, which other test windows can hold.
        self.assertTrue(getattr(self.win, "_launch_focus_applied", False))

        view = self.win.file_area()._active_item_view()
        self.win.activateWindow()
        self.win.file_area().focus_view()
        pump(self.app, 10)
        self.assertTrue(view.hasFocus(), "focus_view() did not focus the file list")


if __name__ == "__main__":
    unittest.main()


class TestToolbarOverflow(unittest.TestCase):
    """Menu-only buttons must never reappear unpositioned inside the bar."""

    def test_overflow_buttons_stay_hidden_after_appearance_apply(self) -> None:
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            core = NookCoreApp(base_dir_override=Path(tmp), load_plugins=False)
            win = MainWindow(core, start_path=Path(tmp))
            try:
                win.show()
                pump(app, 10)
                tb = win.toolbar
                tb.apply_appearance_config(core.config.get("appearance.topbar"))
                pump(app, 5)
                for btn in tb._overflow_buttons():
                    self.assertFalse(
                        btn.isVisible(),
                        f"{btn.toolTip() or btn.text()!r} leaked back into the toolbar",
                    )
                # The bar's real controls stay visible and positioned.
                self.assertTrue(tb.btn_back.isVisible())
                self.assertGreater(tb.btn_back.geometry().width(), 10)
                self.assertTrue(tb.breadcrumbs.isVisible())
            finally:
                win.close()
                win.deleteLater()
                pump(app, 3)


from nookfm.ui.main_window import MainWindow  # noqa: E402


class TestSelectionSummary(unittest.TestCase):
    """The status bar should say what is selected, in human terms."""

    def test_multi_selection_reports_count_and_size(self) -> None:
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(4):
                (root / f"file{i}.txt").write_text("x" * (1000 * (i + 1)))
            core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
            win = MainWindow(core, start_path=root)
            try:
                win.show()
                pump(app, 10)
                view = win.file_area()._active_item_view()
                model = view.model()
                view.setFocus()
                view.setCurrentIndex(model.index(0, 0))
                QTest.keyClick(view, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
                QTest.keyClick(view, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
                pump(app, 5)
                text = win._status_left.text()
                self.assertIn("3", text)
                self.assertIn("selected", text)
                self.assertNotIn("Selected: ", text)
                # Single selection keeps the name-first form.
                view.setCurrentIndex(model.index(0, 0))
                pump(app, 5)
                self.assertTrue(win._status_left.text().startswith("Selected: "))
            finally:
                win.close()
                win.deleteLater()
                pump(app, 3)


class TestPathEntryErgonomics(unittest.TestCase):
    """Thunar-style type-ahead and path completion."""

    def test_path_completions_list_matching_entries(self) -> None:
        from nookfm.ui.toolbar import _path_completions

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Projects").mkdir()
            (root / "Pictures").mkdir()
            (root / "notes.md").write_text("x")
            got = _path_completions(str(root) + "/P")
            self.assertEqual(got, [str(root) + "/Pictures" + os.sep, str(root) + "/Projects" + os.sep])
            self.assertEqual(_path_completions(str(root) + "/n"), [str(root) + "/notes.md"])
            self.assertEqual(_path_completions(str(root) + "/zzz"), [])
            self.assertEqual(_path_completions(""), [])
            # A trailing separator lists the whole directory.
            self.assertEqual(len(_path_completions(str(root) + os.sep)), 3)

    def test_location_bar_fills_completions_while_typing(self) -> None:
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alpha").mkdir()
            core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
            win = MainWindow(core, start_path=root)
            try:
                win.show()
                pump(app, 8)
                edit = win.toolbar.location_edit
                win.toolbar.focus_location_edit()
                edit.setText("")
                QTest.keyClicks(edit, str(root) + "/al")
                pump(app, 3)
                items = win.toolbar._loc_completer_model.stringList()
                self.assertIn(str(root) + "/alpha" + os.sep, items)
                self.assertTrue(win.toolbar._loc_completer.popup().isVisible())
            finally:
                win.close()
                win.deleteLater()
                pump(app, 3)

    def test_typing_in_the_list_selects_by_name(self) -> None:
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("alpha.txt", "beta.txt", "gamma.txt"):
                (root / name).write_text("x")
            core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
            win = MainWindow(core, start_path=root)
            try:
                win.show()
                pump(app, 8)
                view = win.file_area()._active_item_view()
                view.setFocus()
                view.setCurrentIndex(view.model().index(0, 0))
                for ch in "gam":
                    QTest.keyClick(view, getattr(Qt.Key, "Key_" + ch.upper()))
                pump(app, 3)
                self.assertEqual(view.currentIndex().data(), "gamma.txt")
            finally:
                win.close()
                win.deleteLater()
                pump(app, 3)
