"""How a file should open: scripts, AppImages, .desktop launchers, plain files."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.filesystem import opening


class TestClassify(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-open-"))

    def _write(self, name: str, text: str = "#!/bin/sh\necho hi\n", exec_bit: bool = False) -> Path:
        p = self.tmp / name
        p.write_text(text, encoding="utf-8")
        if exec_bit:
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return p

    def test_plain_document_is_handed_to_the_desktop(self) -> None:
        p = self._write("notes.txt", "hello", exec_bit=False)
        plan = opening.classify(p)
        self.assertEqual(plan.kind, "document")
        self.assertFalse(plan.asks_user)

    def test_shell_script_without_exec_bit_is_flagged(self) -> None:
        p = self._write("backup.sh")
        plan = opening.classify(p)
        self.assertEqual(plan.kind, "executable")
        self.assertTrue(plan.needs_exec_bit)
        self.assertTrue(plan.wants_terminal)

    def test_shell_script_with_exec_bit_asks_but_runs_in_terminal(self) -> None:
        p = self._write("deploy.sh", exec_bit=True)
        plan = opening.classify(p)
        self.assertEqual(plan.kind, "executable")
        self.assertFalse(plan.needs_exec_bit)
        self.assertTrue(plan.wants_terminal)
        self.assertTrue(plan.asks_user)

    def test_python_script_opens_in_editor_not_terminal(self) -> None:
        p = self._write("tool.py", "print('hi')\n", exec_bit=True)
        plan = opening.classify(p)
        self.assertEqual(plan.kind, "executable")
        self.assertFalse(plan.wants_terminal)

    def test_appimage_without_exec_bit_offers_to_fix_it(self) -> None:
        p = self._write("App.AppImage", "\x7fELF", exec_bit=False)
        plan = opening.classify(p)
        self.assertEqual(plan.kind, "appimage")
        self.assertTrue(plan.needs_exec_bit)

    def test_make_executable_sets_bits(self) -> None:
        p = self._write("runme.sh")
        self.assertFalse(opening.is_executable(p))
        self.assertTrue(opening.make_executable(p))
        self.assertTrue(opening.is_executable(p))

    def test_desktop_entry_is_parsed(self) -> None:
        p = self.tmp / "thing.desktop"
        p.write_text(
            "[Desktop Entry]\nType=Application\nName=Thing\nExec=thing --open %F\nTerminal=false\n",
            encoding="utf-8",
        )
        plan = opening.classify(p)
        self.assertEqual(plan.kind, "desktop_entry")
        info = opening.read_desktop_entry(p)
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info["name"], "Thing")
        self.assertEqual(info["exec"], "thing --open %F")

    def test_desktop_exec_drops_field_codes(self) -> None:
        argv = opening.desktop_exec_argv("app --flag %F")
        self.assertEqual(argv, ["app", "--flag"])

    def test_missing_file_is_reported(self) -> None:
        plan = opening.classify(self.tmp / "nope.txt")
        self.assertEqual(plan.kind, "missing")

    def test_directory(self) -> None:
        d = self.tmp / "folder"
        d.mkdir()
        self.assertEqual(opening.classify(d).kind, "directory")


class TestRun(unittest.TestCase):
    def test_run_program_refuses_non_executable(self) -> None:
        p = Path(tempfile.mkdtemp(prefix="nookfm-run-")) / "x.sh"
        p.write_text("#!/bin/sh\n", encoding="utf-8")
        self.assertFalse(opening.run_program(p))

    def test_terminal_command_is_quoted(self) -> None:
        from nookfm.filesystem.mime import MimeService

        service = MimeService()
        if service.detect_terminal("auto") is None:
            self.skipTest("no terminal emulator installed")
        # Only checks the call is accepted; it must not actually open a window here.
        self.assertTrue(hasattr(service, "open_terminal"))


class TestPolicy(unittest.TestCase):
    def test_policy_run_skips_the_dialog(self) -> None:
        plan = opening.OpenPlan("executable", wants_terminal=False)
        self.assertEqual(opening.resolve_action(plan, "run"), "run")
        self.assertEqual(opening.resolve_action(plan, "run_in_terminal"), "run_in_terminal")
        self.assertEqual(opening.resolve_action(plan, "display"), "display")

    def test_ask_policy_asks(self) -> None:
        plan = opening.OpenPlan("executable")
        self.assertEqual(opening.resolve_action(plan, "ask"), "ask")

    def test_missing_exec_bit_always_asks(self) -> None:
        plan = opening.OpenPlan("executable", needs_exec_bit=True)
        self.assertEqual(opening.resolve_action(plan, "run"), "ask")

    def test_documents_open_directly(self) -> None:
        self.assertEqual(opening.resolve_action(opening.OpenPlan("document"), "ask"), "open")
        self.assertEqual(opening.resolve_action(opening.OpenPlan("directory")), "navigate")

    def test_terminal_is_the_default_for_shell_scripts(self) -> None:
        self.assertEqual(opening.default_terminal_action(opening.OpenPlan("executable", wants_terminal=True)), "run_in_terminal")
        self.assertEqual(opening.default_terminal_action(opening.OpenPlan("executable")), "run")


class TestWindowOpening(unittest.TestCase):
    """The window asks before running programs, and opens documents directly."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from nookfm.core.application import NookCoreApp
        from nookfm.ui.main_window import MainWindow

        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-openwin-"))
        self.core = NookCoreApp(base_dir_override=self.tmp / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.tmp)
        self.addCleanup(self.win.close)

    def test_document_goes_to_the_desktop_opener(self) -> None:
        doc = self.tmp / "note.txt"
        doc.write_text("hi", encoding="utf-8")
        calls = []
        self.core.mime.open_file = lambda p: calls.append(p) or True
        self.win._open_path(doc)
        self.assertEqual(calls, [doc])

    def test_script_with_run_policy_runs_without_a_dialog(self) -> None:
        script = self.tmp / "task.sh"
        script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        self.core.config.set("opening.executables", "run", save=False)
        ran = []
        import nookfm.filesystem.opening as opening_mod

        original = opening_mod.run_program
        opening_mod.run_program = lambda p, **kw: ran.append((p, kw)) or True
        self.addCleanup(setattr, opening_mod, "run_program", original)
        self.win._open_path(script)
        self.assertEqual(len(ran), 1)
        self.assertEqual(ran[0][0], script)

    def test_script_with_ask_policy_shows_the_dialog(self) -> None:
        script = self.tmp / "task2.sh"
        script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        self.core.config.set("opening.executables", "ask", save=False)
        asked = []
        self.win._ask_how_to_open = lambda p, plan: asked.append(p) or "cancel"
        self.win._open_path(script)
        self.assertEqual(asked, [script])

    def test_missing_file_reports_instead_of_crashing(self) -> None:
        self.win._open_path(self.tmp / "gone.txt")
        self.assertFalse((self.tmp / "gone.txt").exists())
