"""The VLC-redesign theme pair: one orange accent, neutral grays, softened rectangles."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.core.application import NookCoreApp
from nookfm.design.themes import PRESET_THEMES, ThemeManager, build_stylesheet


class TestPresets(unittest.TestCase):
    def test_both_variants_exist(self) -> None:
        for name in ("VLC Redesign Dark", "VLC Redesign Light"):
            self.assertIn(name, PRESET_THEMES)
            tokens = PRESET_THEMES[name]
            self.assertEqual(tokens.name, name)
            self.assertTrue(tokens.description)

    def test_dark_is_orange_on_near_black(self) -> None:
        dark = PRESET_THEMES["VLC Redesign Dark"]
        self.assertTrue(dark.colors.is_dark)
        self.assertEqual(dark.colors.accent.lower(), "#ff8800")
        self.assertEqual(dark.colors.bg_window.lower(), "#0d0d0d")
        # Neutral, not blue: the three channels of every gray surface stay close.
        for hex_value in (dark.colors.bg_surface, dark.colors.bg_surface_alt, dark.colors.text_secondary):
            r, g, b = (int(hex_value[i:i + 2], 16) for i in (1, 3, 5))
            self.assertLess(max(r, g, b) - min(r, g, b), 12, hex_value)

    def test_light_variant_keeps_the_accent_family(self) -> None:
        light = PRESET_THEMES["VLC Redesign Light"]
        self.assertFalse(light.colors.is_dark)
        r, g, b = (int(light.colors.accent[i:i + 2], 16) for i in (1, 3, 5))
        self.assertGreater(r, g)
        self.assertGreater(g, b)

    def test_rectangles_are_softened_not_round(self) -> None:
        for name in ("VLC Redesign Dark", "VLC Redesign Light"):
            radii = PRESET_THEMES[name].radii
            self.assertLessEqual(radii.md, 6)
            self.assertLessEqual(radii.xl, 12)
            self.assertGreaterEqual(radii.sm, 2)

    def test_stylesheet_carries_the_accent(self) -> None:
        qss = build_stylesheet(PRESET_THEMES["VLC Redesign Dark"])
        self.assertIn("#ff8800", qss.lower())
        self.assertIn("#0d0d0d", qss.lower())


class TestThemeManager(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-vlctheme-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.manager = ThemeManager(self.core.config, self.core.events)

    def test_selecting_the_theme(self) -> None:
        self.core.config.set("appearance.theme", "VLC Redesign Dark")
        tokens = self.manager.current_tokens()
        self.assertEqual(tokens.name, "VLC Redesign Dark")
        self.assertEqual(tokens.colors.accent.lower(), "#ff8800")

    def test_accent_override_still_wins(self) -> None:
        self.core.config.set("appearance.theme", "VLC Redesign Dark")
        self.core.config.set("appearance.accent_color", "#22c55e")
        tokens = self.manager.current_tokens()
        self.assertEqual(tokens.colors.accent.lower(), "#22c55e")

    def test_theme_is_listed(self) -> None:
        self.assertIn("VLC Redesign Dark", self.manager.list_theme_names())
        self.assertIn("VLC Redesign Light", self.manager.list_theme_names())


if __name__ == "__main__":
    unittest.main()
