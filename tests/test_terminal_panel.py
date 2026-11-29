"""Embedded terminal: ANSI handling, the shell session, and the panel in the window."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.terminal_panel import AnsiScreen, ShellSession, build_shell_argv, strip_ansi


class AnsiCase(unittest.TestCase):
    def test_plain_text_becomes_lines(self) -> None:
        screen = AnsiScreen()
        screen.feed("one\ntwo\n")
        self.assertEqual(screen.text(), "one\ntwo")

    def test_colour_codes_are_dropped(self) -> None:
        screen = AnsiScreen()
        screen.feed("\x1b[31mred\x1b[0m text\n")
        self.assertEqual(screen.text(), "red text")

    def test_crlf_makes_a_new_line(self) -> None:
        screen = AnsiScreen()
        screen.feed("first\r\nsecond\r\n")
        self.assertEqual(screen.text(), "first\nsecond")

    def test_carriage_return_rewrites_the_line(self) -> None:
        screen = AnsiScreen()
        screen.feed("progress 10%\rprogress 90%\n")
        self.assertEqual(screen.text(), "progress 90%")

    def test_backspace_removes_a_character(self) -> None:
        screen = AnsiScreen()
        screen.feed("ab\bc\n")
        self.assertEqual(screen.text(), "ac")

    def test_clear_line_and_screen(self) -> None:
        screen = AnsiScreen()
        screen.feed("noise\x1b[2Kdone\n")
        self.assertEqual(screen.text(), "done")
        screen.feed("\x1b[2Jfresh\n")
        self.assertEqual(screen.text(), "fresh")

    def test_tabs_become_spaces(self) -> None:
        screen = AnsiScreen()
        screen.feed("a\tb\n")
        self.assertEqual(screen.text(), "a    b")

    def test_strip_ansi_helper(self) -> None:
        self.assertEqual(strip_ansi("\x1b[1;32mok\x1b[0m"), "ok")

    def test_output_is_capped(self) -> None:
        screen = AnsiScreen(max_lines=10)
        for index in range(50):
            screen.feed(f"line {index}\n")
        self.assertLessEqual(len(screen.lines), 10)


class ShellCase(unittest.TestCase):
    def test_shell_argv_points_at_something_real(self) -> None:
        argv = build_shell_argv("/bin/sh")
        self.assertEqual(argv[0], "/bin/sh")
        self.assertTrue(Path(argv[0]).exists())

    def test_session_runs_a_command_and_reports_output(self) -> None:
        work = Path(tempfile.mkdtemp(prefix="nookfm-term-"))
        session = ShellSession(work, "/bin/sh")
        if not session.start():
            self.skipTest("no pty available")
        try:
            session.send_line("echo nook-$((1+1))")
            deadline = time.time() + 5
            seen = ""
            while time.time() < deadline and "nook-2" not in seen:
                seen += session.take_output()
                time.sleep(0.05)
            self.assertIn("nook-2", seen)
        finally:
            session.stop()

    def test_stop_ends_the_session(self) -> None:
        session = ShellSession(Path.home(), "/bin/sh")
        if not session.start():
            self.skipTest("no pty available")
        self.assertTrue(session.is_running())
        session.stop()
        self.assertFalse(session.is_running())


class PanelCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-termpanel-"))
        self.work = self.base / "work"
        self.work.mkdir(parents=True)
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        from nookfm.ui.terminal_panel import TerminalPanel

        self.panel = TerminalPanel(self.core)

    def test_settings_are_read(self) -> None:
        self.assertGreaterEqual(self.panel.minimumHeight(), 120)

    def test_opening_in_a_folder_starts_a_shell(self) -> None:
        self.panel.open_in(self.work)
        self.assertTrue(self.panel.shell_running())
        self.assertIn(str(self.work), self.panel.path_lbl.text())
        self.panel.shutdown()

    def test_clear_empties_the_output(self) -> None:
        self.panel.output.appendPlainText("something")
        self.panel.clear_output()
        self.assertEqual(self.panel.current_text(), "")


class WindowTerminalCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-termwin-"))
        self.work = self.base / "work"
        self.work.mkdir(parents=True)
        (self.work / "a.txt").write_text("x", encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        from nookfm.ui.main_window import MainWindow

        self.win = MainWindow(self.core, start_path=self.work)

    def test_panel_starts_hidden_and_toggles(self) -> None:
        self.assertIsNone(self.win.terminal_panel)  # created lazily on first use
        self.win.toggle_terminal_panel()
        panel = self.win.terminal_panel
        self.assertFalse(panel.isHidden())
        self.win.toggle_terminal_panel()
        self.assertTrue(panel.isHidden())

    def test_switching_it_off_in_settings_blocks_it(self) -> None:
        self.core.config.set("terminal.panel", False)
        self.win.toggle_terminal_panel()
        panel = self.win.terminal_panel
        self.assertTrue(panel is None or panel.isHidden())

    def test_shortcut_is_registered(self) -> None:
        from nookfm.ui.shortcuts import resolve_shortcuts

        resolved = {e.action_id: e.sequence for e in resolve_shortcuts({})}
        self.assertEqual(resolved.get("toggle_terminal"), "Ctrl+`")


if __name__ == "__main__":
    unittest.main()
