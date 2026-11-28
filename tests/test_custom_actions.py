"""Tests for user-defined custom actions."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu

from nookfm.core.application import NookCoreApp
from nookfm.core.custom_actions import (
    CustomAction,
    load_actions,
    run_action,
    save_actions,
)
from nookfm.filesystem.browser import FileEntry


def entry_for(path: Path) -> FileEntry:
    return FileEntry(
        name=path.name,
        path=path,
        is_dir=path.is_dir(),
        is_symlink=False,
        is_hidden=False,
        size=0,
        modified=time.time(),
        created=time.time(),
        mode=0o644,
        mime_type="text/plain",
        category="document",
    )


class TestCustomActionExpansion(unittest.TestCase):
    def test_placeholders_expand_to_selected_paths(self) -> None:
        action = CustomAction(name="Run", command="prog --in %f --dir %d")
        paths = [Path("/tmp/a.txt"), Path("/tmp/b.txt")]
        self.assertEqual(
            action.argv(paths, Path("/tmp")),
            ["prog", "--in", "/tmp/a.txt", "--dir", "/tmp"],
        )
        action_all = CustomAction(name="Run", command="prog %F")
        self.assertEqual(action_all.argv(paths, Path("/tmp")), ["prog", "/tmp/a.txt", "/tmp/b.txt"])

    def test_command_without_placeholders_gets_the_paths_appended(self) -> None:
        action = CustomAction(name="Open", command="xdg-open")
        self.assertEqual(action.argv([Path("/tmp/x.pdf")], Path("/tmp")), ["xdg-open", "/tmp/x.pdf"])

    def test_extension_filter(self) -> None:
        action = CustomAction(name="Pdf", command="zathura", extensions=["pdf"])
        self.assertTrue(action.matches(Path("/tmp/a.PDF")))
        self.assertFalse(action.matches(Path("/tmp/a.txt")))
        self.assertTrue(CustomAction(name="Any", command="x").matches(Path("/tmp/a.txt")))

    def test_config_round_trip_skips_incomplete_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            core = NookCoreApp(base_dir_override=Path(tmp) / "state", load_plugins=False)
            self.assertEqual(load_actions(core.config), [])
            save_actions(core.config, [CustomAction(name="Edit", command="gedit %F", extensions=["txt"])])
            loaded = load_actions(core.config)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "Edit")
            self.assertEqual(loaded[0].extensions, ["txt"])
            core.config.set("actions.custom", [{"name": "", "command": "x"}, {"name": "ok"}])
            self.assertEqual(load_actions(core.config), [])


class TestCustomActionExecution(unittest.TestCase):
    def test_run_action_starts_a_real_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            one = root / "one.txt"
            two = root / "two.txt"
            one.write_text("1")
            two.write_text("2")
            stamp = root / "ran.marker"
            action = CustomAction(name="Touch", command=f"touch {stamp} %F")
            run_action(action, [one, two], root)
            deadline = time.time() + 5
            while time.time() < deadline and not stamp.exists():
                time.sleep(0.05)
            self.assertTrue(stamp.exists(), "custom action command did not run")


class TestCustomActionMenu(unittest.TestCase):
    def test_menu_lists_configured_actions(self) -> None:
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
            save_actions(
                core.config,
                [
                    CustomAction(name="Open in Editor", command="gedit %f", extensions=["txt"]),
                    CustomAction(name="Only PDFs", command="zathura %f", extensions=["pdf"]),
                ],
            )
            from nookfm.ui.context_menus import ContextMenuBuilder

            class Handler:
                calls = []

                def __getattr__(self, name):
                    return lambda *a, **k: Handler.calls.append(name)

            builder = ContextMenuBuilder(core, Handler())
            menu = QMenu()
            txt = root / "note.txt"
            txt.write_text("x")
            builder._add_custom_actions_menu(menu, [entry_for(txt)], root)
            labels = [a.text() for a in menu.actions()]
            self.assertEqual(len(labels), 1)
            sub = menu.actions()[0].menu()
            entries = [a.text() for a in sub.actions()]
            self.assertIn("Open in Editor", entries)
            self.assertNotIn("Only PDFs", entries)
            self.assertIn("Add Custom Action...", entries)
            app.processEvents()
