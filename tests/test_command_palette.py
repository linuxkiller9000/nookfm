"""Command palette: ranking, contents, and running what it lists."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.command_palette import CommandPalette, PaletteCommand, fuzzy_score, rank_commands, window_commands


def command(cid: str, title: str, category: str = "Test", keywords: str = "") -> PaletteCommand:
    return PaletteCommand(command_id=cid, title=title, category=category, run=lambda: None, keywords=keywords)


class RankingCase(unittest.TestCase):
    def test_prefix_beats_a_scattered_match(self) -> None:
        self.assertGreater(fuzzy_score("ren", "Rename"), fuzzy_score("ren", "Reconnect Network"))

    def test_subsequence_matches(self) -> None:
        self.assertIsNotNone(fuzzy_score("swp", "Swap Split Panes"))
        self.assertIsNone(fuzzy_score("zzz", "Swap Split Panes"))

    def test_empty_query_matches_everything(self) -> None:
        self.assertEqual(fuzzy_score("", "anything"), 1)

    def test_word_starts_score_higher(self) -> None:
        self.assertGreater(fuzzy_score("pa", "Paste"), fuzzy_score("pa", "Swap Panes"))

    def test_rank_orders_best_first_and_keeps_order_on_ties(self) -> None:
        commands = [command("a", "Paste"), command("b", "Swap Split Panes"), command("c", "Settings: Git")]
        ranked = rank_commands("s", commands)
        self.assertEqual(ranked[0].command_id, "c")  # shortest title that starts with s
        self.assertEqual([c.command_id for c in rank_commands("", commands)], ["a", "b", "c"])

    def test_rank_drops_non_matches(self) -> None:
        ranked = rank_commands("qqq", [command("a", "Paste"), command("b", "Rename")])
        self.assertEqual(ranked, [])


class PaletteCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-palette-"))
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.palette = CommandPalette(self.core)
        self.palette.set_commands([
            command("a", "Rename"),
            command("b", "Swap Split Panes"),
            command("c", "Settings: Appearance", "Settings"),
        ])

    def test_filtering_updates_the_rows(self) -> None:
        self.assertEqual(self.palette.results.count(), 3)
        self.palette.input.setText("swap")
        self.assertEqual(self.palette.results.count(), 1)
        self.assertEqual(self.palette.visible_commands()[0].command_id, "b")

    def test_enter_runs_the_highlighted_command(self) -> None:
        seen: list[str] = []
        self.palette.set_commands([
            PaletteCommand("x", "Do The Thing", "Test", run=lambda: seen.append("ran")),
        ])
        self.palette.input.setText("thing")
        self.palette.run_current()
        self.assertEqual(seen, ["ran"])

    def test_escape_closes(self) -> None:
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        handled = self.palette.eventFilter(self.palette.input, event)
        self.assertTrue(handled)

    def test_arrow_keys_move_the_selection(self) -> None:
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        self.palette.input.setText("")
        self.palette.results.setCurrentRow(0)
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
        self.assertTrue(self.palette.eventFilter(self.palette.input, event))
        self.assertEqual(self.palette.results.currentRow(), 1)


class WindowCommandsCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-palettewin-"))
        self.work = self.base / "work"
        self.work.mkdir(parents=True)
        (self.work / "a.txt").write_text("x", encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        from nookfm.ui.main_window import MainWindow

        self.win = MainWindow(self.core, start_path=self.work)

    def test_palette_lists_actions_settings_and_views(self) -> None:
        commands = window_commands(self.win)
        ids = {c.command_id for c in commands}
        self.assertIn("action:rename", ids)
        self.assertIn("settings:Appearance", ids)
        self.assertIn("view:grid", ids)
        self.assertGreater(len(commands), 20)

    def test_palette_shortcut_is_bound(self) -> None:
        self.assertEqual(self.core.config.get("shortcuts", {}).get("command_palette", "Ctrl+K"), "Ctrl+K")
        from nookfm.ui.shortcuts import resolve_shortcuts

        resolved = {e.action_id: e.sequence for e in resolve_shortcuts({})}
        self.assertEqual(resolved.get("command_palette"), "Ctrl+K")

    def test_action_command_runs_through_the_shortcut_manager(self) -> None:
        self.assertTrue(self.win.run_shortcut_action("select_all"))
        self.assertFalse(self.win.run_shortcut_action("no_such_action"))

    def test_settings_pages_are_all_present_as_commands(self) -> None:
        commands = [c for c in window_commands(self.win) if c.command_id.startswith("settings:")]
        titles = {c.command_id.split(":", 1)[1] for c in commands}
        self.assertIn("Shortcuts", titles)
        self.assertIn("Custom Actions", titles)


if __name__ == "__main__":
    unittest.main()
