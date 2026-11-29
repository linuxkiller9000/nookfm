"""Tests for name-clash handling on copy, move and paste."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.operations import ConflictAction
from nookfm.ui.dialogs.misc import ConflictDialog


def pump(app: QApplication, rounds: int = 30, delay: float = 0.01) -> None:
    for _ in range(rounds):
        app.processEvents()
        time.sleep(delay)


def pump_until(app: QApplication, predicate, timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class TestConflictDialog(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])

    def _dialog(self, src: Path, dst: Path, remaining: int = 0) -> ConflictDialog:
        return ConflictDialog(src, dst, None, remaining=remaining)

    def test_buttons_set_the_chosen_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "new.txt"
            dst = root / "old.txt"
            src.write_text("incoming")
            dst.write_text("existing")
            for label, expected in (
                ("Replace", ConflictAction.REPLACE),
                ("Skip", ConflictAction.SKIP),
                ("Keep both", ConflictAction.RENAME),
                ("Cancel", ConflictAction.CANCEL),
            ):
                dlg = self._dialog(src, dst)
                target = [b for b in dlg.findChildren(QPushButton) if b.text() == label]
                self.assertTrue(target, f"no {label} button")
                target[0].click()
                self.assertEqual(dlg.action, expected, label)

    def test_apply_to_all_reads_the_checkbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "a.txt"
            dst = root / "b.txt"
            src.write_text("x")
            dst.write_text("y")
            dlg = self._dialog(src, dst, remaining=4)
            dlg._all_cb.setChecked(True)
            dlg._choose(ConflictAction.SKIP)
            self.assertTrue(dlg.apply_to_all)
            self.assertEqual(dlg.action, ConflictAction.SKIP)

    def test_dialog_shows_what_clashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "incoming.txt"
            dst = root / "existing.txt"
            src.write_text("a" * 2048)
            dst.write_text("b" * 1024)
            dlg = self._dialog(src, dst)
            text = " ".join(w.text() for w in dlg.findChildren(QLabel))
            self.assertIn("existing.txt", text)
            self.assertIn("1.0 KiB", text)
            self.assertIn("2.0 KiB", text)


class FakeDialog:
    """Stands in for the modal dialog: answers without blocking."""

    answer = ConflictAction.REPLACE
    apply_all = False
    shown: list[tuple[str, str]] = []

    def __init__(self, src, dst, parent=None, remaining: int = 0) -> None:
        self.action = FakeDialog.answer
        self.apply_to_all = FakeDialog.apply_all
        FakeDialog.shown.append((str(src), str(dst)))

    def exec(self) -> int:
        return 1


class TestConflictPrompt(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        FakeDialog.shown = []
        FakeDialog.answer = ConflictAction.REPLACE
        FakeDialog.apply_all = False

    def test_apply_to_all_asks_once(self) -> None:
        import threading

        from nookfm.ui.conflict_prompt import ConflictPrompt

        FakeDialog.apply_all = True
        with mock.patch("nookfm.ui.conflict_prompt.ConflictDialog", FakeDialog):
            prompt = ConflictPrompt(None)
            answers: list[ConflictAction] = []

            def worker() -> None:
                answers.append(prompt(Path("/a/x"), Path("/b/x")))
                answers.append(prompt(Path("/a/y"), Path("/b/y")))

            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
            pump_until(self.app, lambda: len(answers) == 2, timeout=8)
            thread.join(timeout=5)
            first, second = answers[0], answers[1]
        self.assertEqual(first, ConflictAction.REPLACE)
        self.assertEqual(second, ConflictAction.REPLACE)
        self.assertEqual(len(FakeDialog.shown), 1, "apply-to-all should not ask twice")
        self.assertEqual(prompt.replaced, 2)


class TestOperationsWithResolver(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.src_dir = self.root / "src"
        self.dst_dir = self.root / "dst"
        self.src_dir.mkdir()
        self.dst_dir.mkdir()
        self.src = self.src_dir / "report.txt"
        self.src.write_text("new content")
        self.existing = self.dst_dir / "report.txt"
        self.existing.write_text("old content")
        self.ops = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False).operations

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_replace_overwrites_after_asking(self) -> None:
        asked: list[tuple[Path, Path]] = []

        def resolver(src: Path, dst: Path) -> ConflictAction:
            asked.append((src, dst))
            return ConflictAction.REPLACE

        out = self.ops.copy_items([self.src], self.dst_dir, resolver=resolver)
        self.assertEqual(asked, [(self.src, self.existing)])
        self.assertEqual(out, [self.existing])
        self.assertEqual(self.existing.read_text(), "new content")

    def test_keep_both_creates_a_second_file(self) -> None:
        out = self.ops.copy_items([self.src], self.dst_dir, resolver=lambda s, d: ConflictAction.RENAME)
        self.assertEqual(len(out), 1)
        self.assertNotEqual(out[0], self.existing)
        self.assertTrue(out[0].exists())
        self.assertEqual(self.existing.read_text(), "old content")

    def test_skip_reports_nothing_copied(self) -> None:
        out = self.ops.copy_items([self.src], self.dst_dir, resolver=lambda s, d: ConflictAction.SKIP)
        self.assertEqual(out, [])
        self.assertEqual(self.existing.read_text(), "old content")

    def test_move_with_replace_leaves_one_file(self) -> None:
        out = self.ops.move_items([self.src], self.dst_dir, resolver=lambda s, d: ConflictAction.REPLACE)
        self.assertEqual(out, [self.existing])
        self.assertFalse(self.src.exists())
        self.assertEqual(self.existing.read_text(), "new content")


class TestPasteNeverSilent(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        FakeDialog.shown = []
        FakeDialog.answer = ConflictAction.REPLACE
        FakeDialog.apply_all = False

    def _window(self, root: Path):
        from nookfm.ui.main_window import MainWindow

        core = NookCoreApp(base_dir_override=root / "state", load_plugins=False)
        win = MainWindow(core, start_path=root / "dst")
        win.show()
        pump(self.app, 20)
        return win

    def test_paste_asks_and_replaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "dst").mkdir()
            (root / "src" / "note.txt").write_text("new")
            (root / "dst" / "note.txt").write_text("old")
            win = self._window(root)
            try:
                win._core.clipboard.copy_paths([root / "src" / "note.txt"], cut=False)
                with mock.patch("nookfm.ui.conflict_prompt.ConflictDialog", FakeDialog):
                    win.paste_into_folder(root / "dst")
                    pump_until(self.app, lambda: (root / "dst" / "note.txt").read_text() == "new")
                self.assertEqual((root / "dst" / "note.txt").read_text(), "new")
                self.assertEqual(len(FakeDialog.shown), 1, "paste did not ask about the clash")
                self.assertTrue(win._core.undo.can_undo())
                # Undo brings the replaced file back from Trash.
                worked, _label = win._core.undo.undo()
                self.assertTrue(worked)
                self.assertEqual((root / "dst" / "note.txt").read_text(), "old")
            finally:
                win.close()
                win.deleteLater()
                pump(self.app, 3)

    def test_skipping_everything_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "dst").mkdir()
            (root / "src" / "note.txt").write_text("new")
            (root / "dst" / "note.txt").write_text("old")
            win = self._window(root)
            try:
                win._core.config.set("operations.default_conflict_action", "skip")
                win._core.clipboard.copy_paths([root / "src" / "note.txt"], cut=False)
                win.paste_into_folder(root / "dst")
                pump_until(self.app, lambda: "nothing changed" in win.toast._label.text())
                self.assertIn("nothing changed", win.toast._label.text())
                self.assertEqual((root / "dst" / "note.txt").read_text(), "old")
            finally:
                win.close()
                win.deleteLater()
                pump(self.app, 3)

    def test_failed_transfer_shows_the_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "dst").mkdir()
            bad = root / "src" / "locked.txt"
            bad.write_text("x")
            win = self._window(root)
            try:
                win._core.clipboard.copy_paths([bad], cut=False)
                with mock.patch.object(
                    win._core.operations,
                    "copy_items",
                    side_effect=PermissionError("Permission denied: 'locked.txt'"),
                ):
                    win.paste_into_folder(root / "dst")
                    pump_until(self.app, lambda: "failed" in win.toast._label.text().lower())
                self.assertIn("failed", win.toast._label.text().lower())
                self.assertIn("Permission denied", win.toast._label.text())
            finally:
                win.close()
                win.deleteLater()
                pump(self.app, 3)
