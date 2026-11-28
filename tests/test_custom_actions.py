"""Custom actions: selection matching, placeholders, and the editor round trip."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.custom_actions import CustomAction, load_actions, save_actions
from nookfm.ui.dialogs.custom_actions_editor import CustomActionsEditor


class CustomActionModelCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-actions-"))
        self.dir = self.base / "folder"
        self.dir.mkdir()
        self.file = self.base / "photo.png"
        self.file.write_text("x")
        self.other = self.base / "notes.txt"
        self.other.write_text("x")

    def test_extensions_limit_the_action(self) -> None:
        action = CustomAction(name="Optimise", command="true", extensions=["png"])
        self.assertTrue(action.matches(self.file))
        self.assertFalse(action.matches(self.other))

    def test_target_rules(self) -> None:
        files_only = CustomAction(name="F", command="true", target="files")
        self.assertTrue(files_only.matches_selection([self.file]))
        self.assertFalse(files_only.matches_selection([self.dir]))
        folders_only = CustomAction(name="D", command="true", target="folders")
        self.assertTrue(folders_only.matches_selection([self.dir]))
        self.assertFalse(folders_only.matches_selection([self.file]))
        mixed = CustomAction(name="M", command="true", target="both")
        self.assertTrue(mixed.matches_selection([self.file, self.dir]))
        self.assertFalse(mixed.matches_selection([self.file]))

    def test_single_item_actions_hide_on_multi_selection(self) -> None:
        action = CustomAction(name="One", command="true", multiple=False)
        self.assertTrue(action.matches_selection([self.file]))
        self.assertFalse(action.matches_selection([self.file, self.other]))

    def test_placeholders_expand(self) -> None:
        action = CustomAction(name="X", command="cp %f %d/%n.bak")
        argv = action.argv([self.file], self.dir)
        self.assertEqual(argv, ["cp", str(self.file), f"{self.dir}/{self.file.name}.bak"])

    def test_uri_placeholders(self) -> None:
        action = CustomAction(name="U", command="xdg-open %u")
        argv = action.argv([self.file], self.dir)
        self.assertEqual(argv[0], "xdg-open")
        self.assertTrue(argv[1].startswith("file://"))

    def test_commands_without_placeholders_get_the_selection(self) -> None:
        action = CustomAction(name="N", command="gimp")
        self.assertEqual(action.argv([self.file, self.other], self.dir), ["gimp", str(self.file), str(self.other)])


class CustomActionsEditorCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-actions-ui-"))
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)

    def test_round_trip_through_the_editor(self) -> None:
        save_actions(self.core.config, [CustomAction(name="Open in GIMP", command="gimp %f", extensions=["png"])])
        editor = CustomActionsEditor(self.core)
        self.assertEqual(editor.list.count(), 1)
        editor.list.setCurrentRow(0)
        editor.name_edit.setText("Edit in GIMP")
        editor.target_combo.setCurrentIndex(editor.target_combo.findData("files"))
        editor._save_and_close()
        saved = load_actions(self.core.config)
        self.assertEqual(saved[0].name, "Edit in GIMP")
        self.assertEqual(saved[0].target, "files")

    def test_add_duplicate_remove_and_order(self) -> None:
        editor = CustomActionsEditor(self.core)
        editor._add()
        editor.name_edit.setText("First")
        editor.command_edit.setText("echo %f")
        editor._duplicate()
        self.assertEqual(editor.list.count(), 2)
        editor._move(-1)
        self.assertIn("copy", editor.list.item(0).text())
        editor._remove()
        self.assertEqual(editor.list.count(), 1)
        editor._save_and_close()
        self.assertEqual([a.name for a in load_actions(self.core.config)], ["First"])

    def test_empty_actions_are_dropped_on_save(self) -> None:
        editor = CustomActionsEditor(self.core)
        editor._add()
        editor.name_edit.setText("No command")
        editor.command_edit.setText("")
        editor._save_and_close()
        self.assertEqual(load_actions(self.core.config), [])

    def test_opening_with_saved_actions_enables_the_form(self) -> None:
        save_actions(self.core.config, [CustomAction(name="Edit in GIMP", command="gimp %F", multiple=True, target="files")])
        editor = CustomActionsEditor(self.core)
        self.assertEqual(editor.list.currentRow(), 0)
        self.assertTrue(editor.name_edit.isEnabled())
        self.assertTrue(editor.multiple_box.isChecked())
        self.assertEqual(editor.name_edit.text(), "Edit in GIMP")
        self.assertEqual(editor.target_combo.currentData(), "files")

    def test_form_is_disabled_with_nothing_selected(self) -> None:
        editor = CustomActionsEditor(self.core)
        self.assertFalse(editor.name_edit.isEnabled())
        editor._add()
        self.assertTrue(editor.name_edit.isEnabled())


if __name__ == "__main__":
    unittest.main()
