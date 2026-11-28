"""Tests for the right-click Convert to flow."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry
from nookfm.filesystem.operations import ConflictAction
from nookfm.tasks.models import TaskRecord, TaskStatus


def pump(app, rounds=25, delay=0.01):
    for _ in range(rounds):
        app.processEvents()
        time.sleep(delay)


def entry_for(path: Path) -> FileEntry:
    return FileEntry(
        name=path.name,
        path=path,
        is_dir=path.is_dir(),
        is_symlink=False,
        is_hidden=False,
        size=path.stat().st_size if path.exists() else 0,
        modified=time.time(),
        created=time.time(),
        mode=0o644,
        mime_type="image/jpeg",
        category="image",
    )


class TestConvertTargets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_targets_skip_archives_and_the_source_format(self) -> None:
        img = self.root / "photo.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        targets = self.core.conversions.related_targets(img)
        if not targets:
            self.skipTest("no image engine installed here")
        self.assertNotIn("zip", targets)
        self.assertNotIn("tar", targets)
        self.assertNotIn("jpg", targets)
        self.assertIn("png", targets)
        self.assertLessEqual(len(targets), 9)

    def test_quick_target_sits_next_to_the_source_with_the_new_extension(self) -> None:
        img = self.root / "photo.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        self.assertEqual(self.core.conversions.quick_target_path(img, "png"), self.root / "photo.png")

    def test_quality_default_comes_from_settings(self) -> None:
        img = self.root / "photo.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        self.core.config.set("conversion.quality_preset", "high")
        options = self.core.conversions.quick_options(img, "png")
        self.assertEqual(options.quality_preset, "high")
        self.assertEqual(options.output_dir, self.root)


class TestConvertMenuAndFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_context_menu_offers_convert_to(self) -> None:
        from nookfm.ui.context_menus import ContextMenuBuilder

        img = self.root / "photo.jpg"
        img.write_bytes(b"\xff\xd8\xff")

        class Handler:
            def __getattr__(self, name):
                return lambda *a, **k: None

        builder = ContextMenuBuilder(self.core, Handler())
        menu = QMenu()
        builder._add_convert_to_submenu(menu, [entry_for(img)], self.root)
        titles = [a.text() for a in menu.actions()]
        if not titles:
            self.skipTest("no image engine installed here")
        sub = menu.actions()[0].menu()
        labels = [a.text() for a in sub.actions()]
        self.assertTrue(any(".png" in label for label in labels), labels)

    def test_quick_convert_reports_success_with_a_show_action(self) -> None:
        from nookfm.ui.main_window import MainWindow

        img = self.root / "photo.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        win = MainWindow(self.core, start_path=self.root)
        produced = self.root / "photo.png"
        try:
            win.show()
            pump(self.app, 15)

            def fake_submit(source, options, on_done=None):
                produced.write_bytes(b"\x89PNG")
                record = TaskRecord(operation="Convert", title="t", status=TaskStatus.COMPLETED)

                class Result:
                    outputs = [produced]

                if on_done:
                    on_done(record, Result())
                return record

            with mock.patch.object(self.core.conversions, "submit_conversion", side_effect=fake_submit):
                win.quick_convert([entry_for(img)], "png")
            pump(self.app, 5)
            text = win.toast._label.text()
            self.assertIn("Converted", text)
            self.assertIn("PNG", text)
            self.assertTrue(win.toast._action_btn.isVisible())
            self.assertEqual(win.toast._action_btn.text(), "Show")
        finally:
            win.close()
            win.deleteLater()
            pump(self.app, 3)

    def test_skipping_a_clash_says_so(self) -> None:
        from nookfm.ui.main_window import MainWindow

        img = self.root / "photo.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        clash = self.core.conversions.quick_target_path(img, "png")
        clash.parent.mkdir(parents=True, exist_ok=True)
        clash.write_bytes(b"\x89PNG")
        win = MainWindow(self.core, start_path=self.root)
        try:
            win.show()
            pump(self.app, 15)
            with mock.patch.object(win, "_ask_conflict_now", return_value=ConflictAction.SKIP):
                win.quick_convert([entry_for(img)], "png")
            pump(self.app, 5)
            self.assertIn("Nothing converted", win.toast._label.text())
        finally:
            win.close()
            win.deleteLater()
            pump(self.app, 3)

    def test_a_real_conversion_produces_a_file(self) -> None:
        img = self.root / "photo.jpg"
        # A tiny but valid JPEG so ImageMagick has something real to read.
        import base64

        img.write_bytes(
            base64.b64decode(
                "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
                "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAHwAAAQUBAQEB"
                "AQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1Fh"
                "ByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZ"
                "WmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXG"
                "x8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APn+v//Z"
            )
        )
        targets = self.core.conversions.related_targets(img)
        if "png" not in targets:
            self.skipTest("no image engine installed here")
        result = self.core.conversions.convert_sync(
            img, self.core.conversions.quick_options(img, "png")
        )
        self.assertTrue(result.outputs)
        self.assertEqual(result.outputs[0].suffix, ".png")
        self.assertTrue(result.outputs[0].exists())
