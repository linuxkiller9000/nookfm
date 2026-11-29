"""Per-path custom icons, through gio metadata with a config fallback."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import custom_icons


class CustomIconCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(tempfile.mkdtemp(prefix="nookfm-cicons-"))
        cls.core = NookCoreApp(base_dir_override=cls.base / "state", load_plugins=False)
        cls.icon = cls.base / "star.svg"
        cls.icon.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
            '<rect width="64" height="64" fill="#ff0000"/></svg>',
            encoding="utf-8",
        )

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="dir-", dir=self.base))
        self.target = self.folder / "file.txt"
        self.target.write_text("x", encoding="utf-8")

    def tearDown(self) -> None:
        custom_icons.clear_custom_icon(self.target, self.core.config)

    def test_no_icon_by_default(self) -> None:
        self.assertIsNone(custom_icons.get_custom_icon(self.target, self.core.config))

    def test_set_and_read_through_config_fallback(self) -> None:
        original = custom_icons.write_gio_icon
        custom_icons.write_gio_icon = lambda path, icon: False  # simulate no gvfs
        self.addCleanup(setattr, custom_icons, "write_gio_icon", original)
        self.assertTrue(custom_icons.set_custom_icon(self.target, self.icon, self.core.config))
        self.assertEqual(custom_icons.get_custom_icon(self.target, self.core.config), self.icon.resolve())

    def test_clear_removes_the_choice(self) -> None:
        custom_icons.set_custom_icon(self.target, self.icon, self.core.config)
        custom_icons.clear_custom_icon(self.target, self.core.config)
        self.assertIsNone(custom_icons.get_custom_icon(self.target, self.core.config))

    def test_icons_are_per_path(self) -> None:
        other = self.folder / "other.txt"
        other.write_text("y", encoding="utf-8")
        custom_icons.set_custom_icon(self.target, self.icon, self.core.config)
        self.assertIsNone(custom_icons.get_custom_icon(other, self.core.config))
        custom_icons.clear_custom_icon(other, self.core.config)

    def test_missing_icon_file_is_refused(self) -> None:
        self.assertFalse(custom_icons.set_custom_icon(self.target, self.base / "nope.svg", self.core.config))
        self.assertIsNone(custom_icons.get_custom_icon(self.target, self.core.config))

    def test_folder_icons_work_too(self) -> None:
        custom_icons.set_custom_icon(self.folder, self.icon, self.core.config)
        self.assertEqual(custom_icons.get_custom_icon(self.folder, self.core.config), self.icon.resolve())
        custom_icons.clear_custom_icon(self.folder, self.core.config)

    def test_gio_path_is_used_when_available(self) -> None:
        if custom_icons._gio() is None:
            self.skipTest("gio not installed")
        custom_icons.set_custom_icon(self.target, self.icon, self.core.config)
        raw = custom_icons.read_gio_icon(self.target)
        if raw is None:
            self.skipTest("this filesystem does not support gio metadata")
        self.assertIn("star.svg", raw)


class CustomIconInTheWindow(unittest.TestCase):
    """The file view shows a chosen icon and drops it on reset."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from nookfm.ui.main_window import MainWindow

        self.base = Path(tempfile.mkdtemp(prefix="nookfm-cicon-win-"))
        self.folder = self.base / "work"
        self.folder.mkdir()
        self.target = self.folder / "note.txt"
        self.target.write_text("x", encoding="utf-8")
        self.icon = self.base / "star.svg"
        self.icon.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
            '<rect width="64" height="64" fill="#ff0000"/></svg>',
            encoding="utf-8",
        )
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.folder)
        self.win.show()
        self.app.processEvents()
        self.addCleanup(self.win.close)

    def _entry(self):
        return self.core.browser.stat_entry(self.target)

    def test_chosen_icon_reaches_the_view(self) -> None:
        custom_icons.set_custom_icon(self.target, self.icon, self.core.config)
        icon = self.win.file_area().model._icon_for(self._entry())
        self.assertFalse(icon.isNull())
        pix = icon.pixmap(32, 32).toImage()
        self.assertGreater(pix.pixelColor(16, 16).red(), 200, "the chosen red icon should be shown")

    def test_reset_brings_back_the_default(self) -> None:
        custom_icons.set_custom_icon(self.target, self.icon, self.core.config)
        self.win.reset_icon([self._entry()])
        self.app.processEvents()
        icon = self.win.file_area().model._icon_for(self._entry())
        pix = icon.pixmap(32, 32).toImage()
        self.assertLess(pix.pixelColor(16, 16).red(), 200)

    def test_setting_turns_custom_icons_off(self) -> None:
        custom_icons.set_custom_icon(self.target, self.icon, self.core.config)
        self.core.config.set("icons.use_custom_icons", False, save=False)
        icon = self.win.file_area().model._icon_for(self._entry())
        pix = icon.pixmap(32, 32).toImage()
        self.assertLess(pix.pixelColor(16, 16).red(), 200)
        self.core.config.set("icons.use_custom_icons", True, save=False)
