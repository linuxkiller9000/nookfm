"""Interface looks: a registry of looks, one per part, switchable back to Classic."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QComboBox

from nookfm.core.application import NookCoreApp
from nookfm.core.config import default_config
from nookfm.design.parts import (
    ATLAS,
    CLASSIC,
    LOOKS,
    PART_IDS,
    Look,
    atlas_count,
    atlas_qss,
    is_atlas,
    look_choices,
    look_ids,
    overall_style,
    part_style,
    register_look,
    set_all_parts,
    set_part_style,
    style_map,
)
from nookfm.design.themes import PRESET_THEMES
from nookfm.settings.pages.core_pages import build_appearance_page


class TestLookRegistry(unittest.TestCase):
    def test_classic_and_atlas_are_registered(self) -> None:
        ids = look_ids()
        self.assertIn(CLASSIC, ids)
        self.assertIn(ATLAS, ids)
        labels = dict(look_choices())
        self.assertEqual(labels[CLASSIC], "Classic")
        self.assertEqual(labels[ATLAS], "Hearth")

    def test_a_new_look_can_be_added_and_shows_up(self) -> None:
        register_look(Look("compact", "Compact", "Dense, for small screens"))
        try:
            self.assertIn("compact", look_ids())
            self.assertEqual(dict(look_choices())["compact"], "Compact")
        finally:
            LOOKS[:] = [look for look in LOOKS if look.look_id != "compact"]


class TestPartStyles(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-atlas-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.config = self.core.config

    def test_the_new_look_is_the_default(self) -> None:
        self.assertEqual(overall_style(self.config), ATLAS)
        for part in PART_IDS:
            self.assertEqual(part_style(self.config, part), ATLAS)
        self.assertEqual(atlas_count(self.config), len(PART_IDS))

    def test_classic_is_one_choice_away(self) -> None:
        set_all_parts(self.config, CLASSIC)
        self.assertEqual(overall_style(self.config), CLASSIC)
        self.assertEqual(atlas_count(self.config), 0)

    def test_one_part_can_change_alone(self) -> None:
        # Start from the default (all Hearth), then send one part back to Classic.
        set_part_style(self.config, "toolbar", CLASSIC)
        self.assertFalse(is_atlas(self.config, "toolbar"))
        self.assertTrue(is_atlas(self.config, "sidebar"))
        self.assertEqual(overall_style(self.config), "mixed")
        self.assertEqual(atlas_count(self.config), len(PART_IDS) - 1)

    def test_master_switch_both_ways(self) -> None:
        set_all_parts(self.config, ATLAS)
        self.assertEqual(overall_style(self.config), ATLAS)
        self.assertEqual(atlas_count(self.config), len(PART_IDS))
        set_all_parts(self.config, CLASSIC)
        self.assertEqual(overall_style(self.config), CLASSIC)
        self.assertEqual(atlas_count(self.config), 0)

    def test_unknown_parts_and_unknown_looks_are_safe(self) -> None:
        set_part_style(self.config, "nonsense", ATLAS)
        self.assertNotIn("nonsense", style_map(self.config))
        set_part_style(self.config, "sidebar", "purple")
        self.assertEqual(part_style(self.config, "sidebar"), CLASSIC)

    def test_a_registered_look_can_be_selected_per_part(self) -> None:
        register_look(Look("compact", "Compact"))
        try:
            set_part_style(self.config, "files", "compact")
            self.assertEqual(part_style(self.config, "files"), "compact")
        finally:
            LOOKS[:] = [look for look in LOOKS if look.look_id != "compact"]
            set_part_style(self.config, "files", CLASSIC)

    def test_qss_is_written_for_every_part(self) -> None:
        for part in PART_IDS:
            light = atlas_qss(part)
            dark = atlas_qss(part, dark=True)
            self.assertIn("{", light, part)
            self.assertIn("{", dark, part)
            self.assertNotEqual(light, dark, part)

    def test_defaults_and_themes(self) -> None:
        appearance = default_config()["appearance"]
        self.assertEqual(appearance["ui_style"], ATLAS)
        self.assertEqual(set(appearance["part_styles"].values()), {ATLAS})
        self.assertEqual(appearance["theme"], "Hearth Dark")
        for name in ("Hearth Light", "Hearth Dark"):
            self.assertIn(name, PRESET_THEMES)
        self.assertEqual(PRESET_THEMES["Hearth Light"].density, "spacious")


class TestSettingsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-atlaspage-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)

    @staticmethod
    def _master(page) -> QComboBox:
        for combo in page.findChildren(QComboBox):
            if any(combo.itemData(i) == "mixed" for i in range(combo.count())):
                return combo
        raise AssertionError("no interface-look list on the page")

    def test_master_list_sets_every_part(self) -> None:
        page = build_appearance_page(self.core, None)
        master = self._master(page)
        master.setCurrentIndex(master.findData(ATLAS))
        self.assertEqual(overall_style(self.core.config), ATLAS)
        self.assertEqual(atlas_count(self.core.config), len(PART_IDS))

    def test_back_to_classic(self) -> None:
        page = build_appearance_page(self.core, None)
        master = self._master(page)
        master.setCurrentIndex(master.findData(ATLAS))
        master.setCurrentIndex(master.findData(CLASSIC))
        self.assertEqual(atlas_count(self.core.config), 0)

    def test_every_part_has_its_own_list(self) -> None:
        page = build_appearance_page(self.core, None)
        combos = [
            combo
            for combo in page.findChildren(QComboBox)
            if ATLAS in [combo.itemData(i) for i in range(combo.count())]
        ]
        # one master list plus one list per part
        self.assertGreaterEqual(len(combos), len(PART_IDS) + 1)


if __name__ == "__main__":
    unittest.main()
