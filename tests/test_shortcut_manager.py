"""Shortcuts manager: key parsing, conflicts, the keyboard map and saving bindings."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.ui.dialogs.shortcut_manager import ShortcutManagerDialog
from nookfm.ui.keyboard_map import (
    KEY_ROWS,
    KeyboardMap,
    covered_keys,
    describe_sequence,
    find_conflicts,
    keys_from_sequence,
    normalize_key,
)


class KeyParsingCase(unittest.TestCase):
    def test_keys_from_a_sequence(self) -> None:
        self.assertEqual(keys_from_sequence("Ctrl+Shift+F"), {"CTRL", "SHIFT", "F"})
        self.assertEqual(keys_from_sequence("F5"), {"F5"})
        self.assertEqual(keys_from_sequence("Shift+Delete"), {"SHIFT", "DELETE"})
        self.assertEqual(keys_from_sequence(""), set())

    def test_aliases_and_single_characters(self) -> None:
        self.assertEqual(normalize_key("Control"), "CTRL")
        self.assertEqual(normalize_key("Meta"), "SUPER")
        self.assertEqual(normalize_key("Escape"), "ESC")
        self.assertEqual(normalize_key("q"), "Q")
        self.assertEqual(normalize_key(""), "")

    def test_sequence_is_written_the_way_it_is_said(self) -> None:
        self.assertEqual(describe_sequence("Ctrl+Shift+F"), "Ctrl + Shift + F")
        self.assertEqual(describe_sequence("Alt+Left"), "Alt + Left")

    def test_conflicts_are_grouped_by_key_combination(self) -> None:
        conflicts = find_conflicts({"a": "Ctrl+F", "b": "Ctrl+F", "c": "Ctrl+G"})
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(sorted(next(iter(conflicts.values()))), ["a", "b"])

    def test_no_conflict_for_distinct_bindings(self) -> None:
        self.assertEqual(find_conflicts({"a": "Ctrl+F", "b": "Ctrl+Shift+F"}), {})

    def test_overview_keys_cover_every_binding(self) -> None:
        keys = covered_keys(["Ctrl+F", "Alt+Left"])
        self.assertTrue({"CTRL", "F", "ALT", "LEFT"} <= keys)


class KeyboardMapCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_layout_holds_the_expected_keys(self) -> None:
        labels = {normalize_key(label) for row in KEY_ROWS for label, _ in row}
        for key in ("ESC", "Q", "A", "Z", "CTRL", "ALT", "SHIFT", "SPACE", "ENTER", "F5"):
            self.assertIn(key, labels)

    def test_map_accepts_and_reports_active_keys(self) -> None:
        widget = KeyboardMap()
        widget.set_active_keys(["ctrl", "f"])
        self.assertEqual(widget.active_keys(), {"CTRL", "F"})

    def test_map_paints_without_error(self) -> None:
        widget = KeyboardMap()
        widget.resize(560, 180)
        widget.set_active_keys({"CTRL", "SHIFT", "F"})
        pix = widget.grab()
        self.assertFalse(pix.isNull())
        self.assertEqual(pix.width(), 560)


class ShortcutManagerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-keys-"))
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)

    def test_dialog_lists_every_catalog_action(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        self.assertGreaterEqual(dialog.list.count(), len(DEFAULT_SHORTCUTS))
        self.assertTrue(dialog.editor.isEnabled())

    def test_search_narrows_the_list(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        before = dialog.list.count()
        dialog.search.setText("rename")
        self.assertLess(dialog.list.count(), before)
        self.assertGreaterEqual(dialog.list.count(), 1)

    def test_recording_a_binding_updates_the_row_and_the_map(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        dialog.search.setText("rename")
        dialog.list.setCurrentRow(0)
        action_id = dialog._selected_id()
        dialog.editor.setKeySequence(QKeySequence("Ctrl+Shift+R"))
        dialog._apply_editor()
        self.assertEqual(dialog.bindings()[action_id], "Ctrl+Shift+R")
        self.assertIn("R", dialog.keyboard.active_keys())
        self.assertIn("CTRL", dialog.keyboard.active_keys())

    def test_conflict_is_reported(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        dialog.search.setText("rename")
        dialog.list.setCurrentRow(0)
        dialog.editor.setKeySequence(QKeySequence("Ctrl+C"))
        dialog._apply_editor()
        self.assertIn("also used by", dialog.conflict_lbl.text())
        self.assertTrue(dialog.conflicts())

    def test_clearing_a_binding(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        dialog.search.setText("rename")
        dialog.list.setCurrentRow(0)
        action_id = dialog._selected_id()
        dialog._clear_binding()
        self.assertEqual(dialog.bindings()[action_id], "")

    def test_reset_this_action_and_all(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        dialog.search.setText("rename")
        dialog.list.setCurrentRow(0)
        action_id = dialog._selected_id()
        dialog.editor.setKeySequence(QKeySequence("Ctrl+Alt+9"))
        dialog._apply_editor()
        dialog._reset_current()
        self.assertEqual(dialog.bindings()[action_id], DEFAULT_SHORTCUTS[action_id])
        dialog.editor.setKeySequence(QKeySequence("Ctrl+Alt+8"))
        dialog._apply_editor()
        dialog._reset_all()
        for action_id, sequence in dialog.bindings().items():
            self.assertEqual(sequence, str(DEFAULT_SHORTCUTS.get(action_id, "")))

    def test_saving_stores_only_changed_bindings(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        dialog.search.setText("rename")
        dialog.list.setCurrentRow(0)
        action_id = dialog._selected_id()
        dialog.editor.setKeySequence(QKeySequence("Ctrl+Shift+R"))
        dialog._apply_editor()
        dialog._save_and_close()
        saved = self.core.config.get("shortcuts", {})
        self.assertEqual(saved.get(action_id), "Ctrl+Shift+R")
        self.assertEqual(len(saved), 1)

    def test_overview_lights_every_binding(self) -> None:
        dialog = ShortcutManagerDialog(self.core)
        dialog.overview_btn.setChecked(True)
        self.assertIn("CTRL", dialog.keyboard.active_keys())
        self.assertIn("F", dialog.keyboard.active_keys())


if __name__ == "__main__":
    unittest.main()
