"""Real application icons: .desktop Icon= keys, AppImages, Windows programs."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import app_icons

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
    '<rect width="64" height="64" fill="#22c55e"/></svg>'
)


class AppIconCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-appicons-"))
        self.cache = self.base / "cache"
        self.icon = self.base / "app.svg"
        self.icon.write_text(SVG, encoding="utf-8")

    def test_desktop_entry_with_absolute_icon(self) -> None:
        entry = self.base / "thing.desktop"
        entry.write_text(
            f"[Desktop Entry]\nType=Application\nName=Thing\nExec=thing\nIcon={self.icon}\n",
            encoding="utf-8",
        )
        self.assertEqual(app_icons.desktop_icon(entry), self.icon)

    def test_desktop_entry_with_theme_name_falls_back_gracefully(self) -> None:
        entry = self.base / "other.desktop"
        entry.write_text(
            "[Desktop Entry]\nType=Application\nName=Other\nExec=other\nIcon=definitely-not-a-real-icon-name\n",
            encoding="utf-8",
        )
        self.assertIsNone(app_icons.desktop_icon(entry))

    def test_desktop_entry_without_icon(self) -> None:
        entry = self.base / "bare.desktop"
        entry.write_text("[Desktop Entry]\nType=Application\nName=Bare\nExec=bare\n", encoding="utf-8")
        self.assertIsNone(app_icons.desktop_icon(entry))

    def test_icon_is_not_read_from_the_wrong_section(self) -> None:
        entry = self.base / "multi.desktop"
        entry.write_text(
            "[Desktop Entry]\nType=Application\nName=Multi\nExec=multi\n"
            "[Desktop Action New]\nName=New\nExec=multi --new\nIcon=" + str(self.icon) + "\n",
            encoding="utf-8",
        )
        self.assertIsNone(app_icons.desktop_icon(entry), "Icon= from an action group is not the app icon")

    def test_theme_icon_search_finds_a_local_theme_file(self) -> None:
        theme = self.base / "icons" / "Demo" / "scalable" / "apps"
        theme.mkdir(parents=True)
        target = theme / "demo-app.svg"
        target.write_text(SVG, encoding="utf-8")
        found = app_icons.find_theme_icon("demo-app", extra_dirs=(self.base / "icons",))
        self.assertEqual(found, target)

    def test_cache_round_trip_and_clear(self) -> None:
        source = self.base / "src.png"
        source.write_bytes(b"\x89PNG\r\n\x1a\n")
        target = self.base / "program.AppImage"
        target.write_bytes(b"x")
        cached = app_icons._save_cached(target, source, self.cache)
        self.assertIsNotNone(cached)
        self.assertEqual(app_icons._existing_cached(target, self.cache), cached)
        self.assertGreaterEqual(app_icons.clear_cache(self.cache), 1)
        self.assertIsNone(app_icons._existing_cached(target, self.cache))

    def test_unknown_kind_returns_none(self) -> None:
        plain = self.base / "notes.txt"
        plain.write_text("x", encoding="utf-8")
        self.assertIsNone(app_icons.icon_for_path(plain, self.cache))

    def test_appimage_without_exec_bit_is_skipped(self) -> None:
        image = self.base / "Fake.AppImage"
        image.write_bytes(b"not really an appimage")
        self.assertIsNone(app_icons.appimage_icon(image, self.cache))

    def test_windows_icon_without_icoutils_returns_none(self) -> None:
        if app_icons.shutil.which("wrestool") and app_icons.shutil.which("icotool"):
            self.skipTest("icoutils installed here; the no-tool path cannot be observed")
        exe = self.base / "setup.exe"
        exe.write_bytes(b"MZ")
        self.assertIsNone(app_icons.windows_icon(exe, self.cache))


class AppIconsInTheView(unittest.TestCase):
    """.desktop launchers show their own icon in the file list."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from nookfm.ui.main_window import MainWindow

        self.base = Path(tempfile.mkdtemp(prefix="nookfm-appicon-view-"))
        self.folder = self.base / "apps"
        self.folder.mkdir()
        self.icon = self.base / "green.svg"
        self.icon.write_text(SVG, encoding="utf-8")
        self.launcher = self.folder / "green.desktop"
        self.launcher.write_text(
            f"[Desktop Entry]\nType=Application\nName=Green\nExec=green\nIcon={self.icon}\n",
            encoding="utf-8",
        )
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.folder)
        self.win.show()
        self.app.processEvents()
        self.addCleanup(self.win.close)

    def test_launcher_icon_is_used(self) -> None:
        import time

        entry = self.core.browser.stat_entry(self.launcher)
        icon = self.win.file_area().model._icon_for(entry)
        deadline = time.time() + 5
        while time.time() < deadline:
            self.app.processEvents()
            icon = self.win.file_area().model._icon_for(entry)
            if icon.pixmap(32, 32).toImage().pixelColor(16, 16).green() > 150:
                break
            time.sleep(0.05)
        pix = icon.pixmap(32, 32).toImage()
        self.assertGreater(pix.pixelColor(16, 16).green(), 150, "the launcher's own green icon should be shown")

    def test_setting_can_turn_program_icons_off(self) -> None:
        self.core.config.set("icons.app_icons", False, save=False)
        entry = self.core.browser.stat_entry(self.launcher)
        icon = self.win.file_area().model._icon_for(entry)
        pix = icon.pixmap(32, 32).toImage()
        self.assertLess(pix.pixelColor(16, 16).green(), 150)
        self.core.config.set("icons.app_icons", True, save=False)
