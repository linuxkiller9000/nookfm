"""The toolbar takes its look from the registry, and the palette is one key away."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_all_parts, set_part_style
from nookfm.ui.toolbar import NookToolbar


class TestToolbarLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-toolbarlook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.bar = NookToolbar()

    def tearDown(self) -> None:
        self.bar.deleteLater()

    def test_atlas_is_the_default_look(self) -> None:
        self.bar.apply_look(self.core.config)
        self.assertEqual(self.bar.objectName(), "TopBar")
        self.assertIn("TopBar", self.bar.styleSheet())
        self.assertGreaterEqual(self.bar.minimumHeight(), 44)

    def test_atlas_bar_matches_a_dark_theme(self) -> None:
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.bar.apply_look(self.core.config)
        sheet = self.bar.styleSheet()
        self.assertIn("#1c1c1b", sheet)
        self.assertNotIn("#fbfbfa", sheet)

    def test_atlas_bar_matches_a_light_theme(self) -> None:
        self.core.config.set("appearance.theme", "Hearth Light")
        self.bar.apply_look(self.core.config)
        sheet = self.bar.styleSheet()
        self.assertIn("#ffffff", sheet)
        self.assertNotIn("#1c1c1b", sheet)

    def test_theme_darkness_comes_from_the_theme(self) -> None:
        from nookfm.design.parts import theme_is_dark

        self.core.config.set("appearance.theme", "Hearth Dark")
        self.assertTrue(theme_is_dark(self.core.config))
        self.core.config.set("appearance.theme", "Hearth Light")
        self.assertFalse(theme_is_dark(self.core.config))

    def test_tint_keeps_a_null_icon_alone(self) -> None:
        from PySide6.QtGui import QIcon

        from nookfm.design.parts import tint_icon

        blank = QIcon()
        self.assertTrue(tint_icon(blank, "#ffffff").isNull())

    def test_classic_restores_the_old_bar(self) -> None:
        set_all_parts(self.core.config, ATLAS)
        self.bar.apply_look(self.core.config)
        set_part_style(self.core.config, "toolbar", CLASSIC)
        self.bar.apply_look(self.core.config)
        self.assertEqual(self.bar.objectName(), "ToolbarFrame")
        self.assertEqual(self.bar.styleSheet(), "")
        self.assertEqual(self.bar.minimumHeight(), 0)

    def test_the_palette_button_is_in_the_bar_with_its_key(self) -> None:
        self.assertIn("Ctrl+K", self.bar.btn_palette.text())
        self.assertIn("command_palette", self.bar._element_map)
        self.assertIn(self.bar.btn_palette, self.bar._element_map["command_palette"])

    def test_palette_button_emits(self) -> None:
        seen: list[int] = []
        self.bar.palette_requested.connect(lambda: seen.append(1))
        self.bar.btn_palette.click()
        self.assertEqual(seen, [1])

    def test_turning_the_palette_off_hides_it(self) -> None:
        self.bar.apply_appearance_config({"command_palette": False})
        self.assertTrue(self.bar.btn_palette.isHidden())
        self.bar.apply_appearance_config({"command_palette": True})
        self.assertFalse(self.bar.btn_palette.isHidden())


if __name__ == "__main__":
    unittest.main()
