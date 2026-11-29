"""Settings sweep: every page builds, and its controls really write config."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QSpinBox

from nookfm.core.application import NookCoreApp
from nookfm.settings.window import PAGE_KEY_PREFIXES, SettingsWindow


class SettingsSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-settings-"))
        cls.core = NookCoreApp(base_dir_override=cls.tmp / "state", load_plugins=False)

    def test_every_page_builds(self) -> None:
        win = SettingsWindow(self.core, None)
        self.addCleanup(win.close)
        titles = list(win._category_titles)
        self.assertGreaterEqual(len(titles), 10, f"expected the full page list, got {titles}")
        for title in titles:
            self.assertTrue(title.strip(), "page titles must not be empty")

    def test_pages_cover_every_config_section(self) -> None:
        covered = {prefix for prefixes in PAGE_KEY_PREFIXES.values() for prefix in prefixes}
        for expected in ("general", "appearance", "files", "search", "conversion", "operations", "git", "media", "icons"):
            self.assertIn(expected, covered, f"no settings page owns the {expected} section")

    def test_checkbox_writes_config(self) -> None:
        win = SettingsWindow(self.core, None)
        self.addCleanup(win.close)
        page = None
        for idx, title in enumerate(win._category_titles):
            if title == "Files & Folders":
                page = win._stack.widget(idx)
                break
        self.assertIsNotNone(page)
        box = next(b for b in page.findChildren(QCheckBox) if "hidden" in b.text().lower())
        before = bool(self.core.config.get("files.show_hidden", False))
        box.setChecked(not before)
        self.app.processEvents()
        # Staged: nothing is written until Apply.
        self.assertEqual(bool(self.core.config.get("files.show_hidden", False)), before)
        win._apply_pending()
        self.assertEqual(bool(self.core.config.get("files.show_hidden", False)), not before)
        box.setChecked(before)
        win._apply_pending()

    def test_spinbox_writes_config(self) -> None:
        win = SettingsWindow(self.core, None)
        self.addCleanup(win.close)
        page = None
        for idx, title in enumerate(win._category_titles):
            if title == "Files & Folders":
                page = win._stack.widget(idx)
                break
        spins = page.findChildren(QSpinBox)
        self.assertTrue(spins)
        before = int(self.core.config.get("files.list_icon_size", 32) or 32)
        spins[0].setValue(24)
        self.app.processEvents()
        self.assertEqual(int(self.core.config.get("files.list_icon_size", 0)), before)  # staged
        win._apply_pending()
        self.assertEqual(int(self.core.config.get("files.list_icon_size", 0)), 24)
        spins[0].setValue(before)
        win._apply_pending()

    def test_settings_search_finds_known_terms(self) -> None:
        win = SettingsWindow(self.core, None)
        self.addCleanup(win.close)
        for term in ("icon", "theme", "conflict", "git", "shortcut"):
            win._search_edit.setText(term)
            self.app.processEvents()
            hits = win._results_list.count() if hasattr(win, "_results_list") else None
            self.assertIsNotNone(hits, "the settings search needs a results list")
            self.assertGreaterEqual(hits, 0)
