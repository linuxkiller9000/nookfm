"""Icon packs: choose a pack folder, load by category, fall back to built-ins."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.config import default_config
from nookfm.settings.pages.feature_pages import build_icons_page
from nookfm.ui import icons

RED_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
    '<rect width="64" height="64" fill="#ff0000"/></svg>'
)
BLUE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
    '<rect width="64" height="64" fill="#0000ff"/></svg>'
)


def _center_color(icon) -> QColor:
    img = icon.pixmap(32, 32).toImage()
    return img.pixelColor(img.width() // 2, img.height() // 2)


class TestIconPacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-icons-"))
        cls.pack_root = cls.tmp / "packs"
        cls.pack = cls.pack_root / "gemini-pack"
        cls.pack.mkdir(parents=True)
        (cls.pack / "folder.svg").write_text(RED_SVG, encoding="utf-8")
        (cls.pack / "file-image.svg").write_text(BLUE_SVG, encoding="utf-8")
        cls.state = cls.tmp / "state"
        cls.core = NookCoreApp(base_dir_override=cls.state, load_plugins=False)

    def tearDown(self) -> None:
        icons.configure_theme(None, name=icons.BUILTIN_PACK)

    def test_settings_exist(self) -> None:
        cfg = default_config()["icons"]
        self.assertEqual(cfg["pack"], icons.BUILTIN_PACK)
        self.assertIn("pack_dir", cfg)
        self.assertTrue(cfg["use_for_folders"])

    def test_pack_folder_is_discovered(self) -> None:
        self.assertIn("gemini-pack", icons.list_icon_packs(self.pack_root))
        self.assertEqual(icons.list_icon_packs(self.tmp / "missing"), [])

    def test_pack_icon_replaces_builtin(self) -> None:
        builtin = _center_color(icons.category_icon("folder"))
        icons.configure_theme(self.pack_root, name="gemini-pack")
        packed = _center_color(icons.category_icon("folder"))
        self.assertNotEqual(builtin.getRgb(), packed.getRgb())
        self.assertGreater(packed.red(), 200)
        self.assertLess(packed.green(), 80)

    def test_alias_names_are_matched(self) -> None:
        icons.configure_theme(self.pack_root, name="gemini-pack")
        colour = _center_color(icons.category_icon("image"))
        self.assertGreater(colour.blue(), 200)

    def test_missing_category_falls_back(self) -> None:
        icons.configure_theme(self.pack_root, name="gemini-pack")
        builtin_video = None
        icons.configure_theme(None, name=icons.BUILTIN_PACK)
        builtin_video = _center_color(icons.category_icon("video"))
        icons.configure_theme(self.pack_root, name="gemini-pack")
        packed_video = _center_color(icons.category_icon("video"))
        self.assertEqual(builtin_video.getRgb(), packed_video.getRgb())

    def test_folders_can_opt_out(self) -> None:
        icons.configure_theme(None, name=icons.BUILTIN_PACK)
        builtin = _center_color(icons.category_icon("folder"))
        icons.configure_theme(self.pack_root, name="gemini-pack", use_for_folders=False)
        now = _center_color(icons.category_icon("folder"))
        self.assertEqual(builtin.getRgb(), now.getRgb())

    def test_apply_from_config(self) -> None:
        self.core.config.set("icons.pack_dir", str(self.pack_root), save=False)
        self.core.config.set("icons.pack", "gemini-pack", save=False)
        icons.apply_from_config(self.core.config)
        self.assertTrue(icons.active_pack()["enabled"])
        self.assertEqual(icons.active_pack()["name"], "gemini-pack")
        self.assertGreater(_center_color(icons.category_icon("folder")).red(), 200)

        self.core.config.set("icons.pack", icons.BUILTIN_PACK, save=False)
        icons.apply_from_config(self.core.config)
        self.assertFalse(icons.active_pack()["enabled"])

    def test_icons_page_lists_packs(self) -> None:
        self.core.config.set("icons.pack_dir", str(self.pack_root), save=False)
        page = build_icons_page(self.core, None)
        from PySide6.QtWidgets import QComboBox

        combo = page.findChildren(QComboBox)[0]
        items = [combo.itemData(i) for i in range(combo.count())]
        self.assertIn(icons.BUILTIN_PACK, items)
        self.assertIn("gemini-pack", items)
        combo.setCurrentIndex(items.index("gemini-pack"))
        self.assertEqual(str(self.core.config.get("icons.pack", "")), "gemini-pack")
        self.assertTrue(icons.active_pack()["enabled"])
