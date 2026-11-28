"""Unit tests for Zen-inspired layouts, topbar elements, single-tab collapse/exit, hover-select, and settings search."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.design.themes import PRESET_THEMES, build_stylesheet
from nookfm.settings.search import SettingSearchRecord, filter_setting_records
from nookfm.ui.layouts import (
    DEFAULT_TOPBAR_ELEMENTS,
    TOPBAR_ELEMENT_LABELS,
    WINDOW_LAYOUTS,
    resolve_layout,
    should_close_window_on_last_tab,
    should_collapse_tab_bar,
    should_hover_select,
)


class TestLayoutsTabsAndSettingsSearch(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nookfm_test_layouts_")
        self.paths = AppPaths.resolve(base_override=Path(self._tmp.name))
        self.events = EventBus()
        self.config = ConfigManager(self.paths, self.events)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_layouts_and_classic_default(self) -> None:
        self.assertEqual(self.config.get("appearance.layout"), "classic")
        ids = [spec.layout_id for spec in WINDOW_LAYOUTS]
        self.assertEqual(ids[0], "classic")
        self.assertIn("zen_sidebar", ids)
        self.assertIn("zen_single", ids)
        self.assertIn("zen_compact", ids)
        self.assertIn("zen_clean", ids)

        classic = resolve_layout("classic")
        self.assertFalse(classic.uses_vertical_tabs)
        self.assertFalse(classic.auto_hide_chrome)

        zen_compact = resolve_layout("zen_compact")
        self.assertTrue(zen_compact.uses_vertical_tabs)
        self.assertTrue(zen_compact.auto_hide_chrome)

        self.assertEqual(resolve_layout("nonexistent").layout_id, "classic")

    def test_topbar_elements_persistence(self) -> None:
        els = dict(DEFAULT_TOPBAR_ELEMENTS)
        self.assertEqual(len(els), len(TOPBAR_ELEMENT_LABELS))
        self.assertTrue(all(els.values()))

        els["zoxide"] = False
        els["batch"] = False
        self.config.set("appearance.topbar_elements", els)

        reloaded = ConfigManager(self.paths, EventBus())
        loaded_els = reloaded.get("appearance.topbar_elements")
        self.assertFalse(loaded_els["zoxide"])
        self.assertFalse(loaded_els["batch"])
        self.assertTrue(loaded_els["location_bar"])

    def test_single_tab_collapse_and_close_last_tab_exits(self) -> None:
        self.assertTrue(bool(self.config.get("appearance.auto_collapse_single_tab")))
        self.assertTrue(should_collapse_tab_bar(1, True))
        self.assertFalse(should_collapse_tab_bar(2, True))
        self.assertFalse(should_collapse_tab_bar(1, False))

        self.assertTrue(should_close_window_on_last_tab(1, False))
        self.assertFalse(should_close_window_on_last_tab(1, True))
        self.assertFalse(should_close_window_on_last_tab(2, False))

    def test_hover_select_and_adjustable_delay(self) -> None:
        self.assertEqual(self.config.get("files.hover_select_mode"), "single_click_only")
        self.assertEqual(self.config.get("files.hover_select_delay_ms"), 180)

        self.assertTrue(should_hover_select("single", "single_click_only", True))
        self.assertTrue(should_hover_select("single", "single_click_only", False))
        self.assertFalse(should_hover_select("double", "single_click_only", True))
        self.assertTrue(should_hover_select("double", "always", True))
        self.assertFalse(should_hover_select("single", "off", True))

        self.config.set("files.hover_select_mode", "always")
        self.config.set("files.hover_select_delay_ms", 90)
        reloaded = ConfigManager(self.paths, EventBus())
        self.assertEqual(reloaded.get("files.hover_select_mode"), "always")
        self.assertEqual(reloaded.get("files.hover_select_delay_ms"), 90)

    def test_settings_search_index_matching(self) -> None:
        records = [
            SettingSearchRecord(0, "General", "Open Items On", "double single click"),
            SettingSearchRecord(0, "General", "Hover Select Delay", "ms instant single click"),
            SettingSearchRecord(1, "Appearance", "Workspace Layout", "classic zen vertical single compact floating"),
            SettingSearchRecord(1, "Appearance", "Top Bar Elements", "nav breadcrumbs zoxide search ffc batch"),
            SettingSearchRecord(1, "Appearance", "Single-Tab Collapse", "auto collapse 1 tab hover reveal close exit"),
            SettingSearchRecord(9, "Keyboard", "Shortcut: Zoxide Quick Jump", "Ctrl+J"),
        ]
        zen_hits = filter_setting_records(records, "zen layout")
        self.assertEqual(len(zen_hits), 1)
        self.assertEqual(zen_hits[0].title, "Workspace Layout")

        topbar_hits = filter_setting_records(records, "top bar")
        self.assertEqual(topbar_hits[0].title, "Top Bar Elements")

        hover_hits = filter_setting_records(records, "hover")
        self.assertEqual({h.title for h in hover_hits}, {"Hover Select Delay", "Single-Tab Collapse"})
        self.assertEqual(filter_setting_records(records, ""), [])

    def test_qss_contains_zen_and_tab_collapse_selectors(self) -> None:
        for tok in PRESET_THEMES.values():
            qss = build_stylesheet(tok)
            self.assertIn("QFrame#SingleTabHoverStrip", qss)
            self.assertIn("QFrame#VerticalTabsRail", qss)
            self.assertIn("QFrame#ZenTopHoverTrigger", qss)
            self.assertIn("QFrame#ZenCanvasFrame", qss)


if __name__ == "__main__":
    unittest.main()
