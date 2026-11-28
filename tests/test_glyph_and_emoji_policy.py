"""No emoji in the interface, and symbols degrade to plain text."""

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.config import default_config
from nookfm.ui import glyphs

PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "nookfm"

# Emoji, pictographs and dingbats. Arrows and geometric shapes are typography,
# not emoji, so they are allowed as plain text.
EMOJI_PATTERN = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF\U0000FE0F]")


class TestNoEmoji(unittest.TestCase):
    def test_source_has_no_emoji(self) -> None:
        offenders = []
        for path in PACKAGE_ROOT.rglob("*.py"):
            if path.name == "glyphs.py":
                continue  # the glyph table is where symbols are defined
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                match = EMOJI_PATTERN.search(line)
                if match:
                    offenders.append(f"{path.relative_to(PACKAGE_ROOT)}:{number} {match.group(0)!r}")
        self.assertEqual(offenders, [], "emoji found in interface strings: " + "; ".join(offenders[:10]))

    def test_glyph_table_has_no_emoji(self) -> None:
        for name, (nerd, plain) in glyphs.GLYPHS.items():
            self.assertFalse(EMOJI_PATTERN.search(nerd), f"glyph {name} is an emoji")
            self.assertFalse(EMOJI_PATTERN.search(plain), f"fallback for {name} is an emoji")


class TestGlyphStyles(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        glyphs.set_style("text")

    def test_plain_text_style_never_returns_glyphs(self) -> None:
        glyphs.set_style("text")
        for name in glyphs.GLYPHS:
            value = glyphs.glyph(name)
            self.assertTrue(all(ord(ch) < 0x2000 for ch in value), f"{name} returned a glyph in text mode")

    def test_nerd_style_falls_back_when_the_font_is_missing(self) -> None:
        glyphs.set_style("nerd")
        if glyphs.nerd_font_installed():
            self.skipTest("a Nerd Font is installed here, so the fallback path cannot be observed")
        for name in glyphs.GLYPHS:
            value = glyphs.glyph(name)
            self.assertTrue(all(ord(ch) < 0x2000 for ch in value))

    def test_unknown_name_is_empty_not_a_box(self) -> None:
        self.assertEqual(glyphs.glyph("does-not-exist"), "")

    def test_explicit_fallback_wins(self) -> None:
        glyphs.set_style("text")
        self.assertEqual(glyphs.glyph("close", "x"), "x")

    def test_config_style_is_applied(self) -> None:
        self.assertIn("icon_style", default_config()["icons"])
        class Cfg(dict):
            def get(self, key, default=None):
                return dict.get(self, key, default)

        cfg = Cfg({"icons.icon_style": "text"})
        glyphs.apply_from_config(cfg)
        self.assertEqual(glyphs.current_style(), "text")
