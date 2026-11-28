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
        self.assertEqual(cfg["pack"], "MonoSlate-Dark", "the shipped pack is the default")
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


class TestFreedesktopPack(unittest.TestCase):
    """A real icon theme (index.theme + scalable/<context>) loads like a flat pack."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-fdo-"))
        cls.root = cls.tmp / "packs"
        theme = cls.root / "Demo-Theme"
        (theme / "scalable" / "places").mkdir(parents=True)
        (theme / "scalable" / "mimetypes").mkdir(parents=True)
        (theme / "scalable" / "apps").mkdir(parents=True)
        (theme / "index.theme").write_text(
            "[Icon Theme]\nName=Demo Theme\nDirectories=scalable/places,scalable/mimetypes\n",
            encoding="utf-8",
        )
        (theme / "scalable" / "places" / "folder.svg").write_text(RED_SVG, encoding="utf-8")
        (theme / "scalable" / "places" / "user-home.svg").write_text(BLUE_SVG, encoding="utf-8")
        (theme / "scalable" / "mimetypes" / "image-x-generic.svg").write_text(BLUE_SVG, encoding="utf-8")
        # An app icon with the same stem as a file type must not win.
        (theme / "scalable" / "apps" / "text-x-generic.svg").write_text(RED_SVG, encoding="utf-8")
        (theme / "scalable" / "mimetypes" / "text-x-generic.svg").write_text(BLUE_SVG, encoding="utf-8")
        cls.theme = theme
        cls.core = NookCoreApp(base_dir_override=cls.tmp / "state", load_plugins=False)

    def tearDown(self) -> None:
        icons.configure_theme(None, name=icons.BUILTIN_PACK)

    def test_nested_theme_is_discovered(self) -> None:
        self.assertIn("Demo-Theme", icons.list_icon_packs(self.root))

    def test_display_name_comes_from_index_theme(self) -> None:
        self.assertEqual(icons.pack_display_name(self.theme), "Demo Theme")

    def test_scalable_folder_icon_is_used(self) -> None:
        icons.configure_theme(self.root, name="Demo-Theme")
        colour = _center_color(icons.category_icon("folder"))
        self.assertGreater(colour.red(), 200)

    def test_mimetypes_beat_app_icons_with_the_same_name(self) -> None:
        icons.configure_theme(self.root, name="Demo-Theme")
        colour = _center_color(icons.category_icon("text"))
        self.assertGreater(colour.blue(), 200, "mimetypes/text-x-generic must win over apps/text-x-generic")

    def test_named_icon_reads_freedesktop_names(self) -> None:
        icons.configure_theme(self.root, name="Demo-Theme")
        icon = icons.named_icon("user-home")
        self.assertIsNotNone(icon)
        self.assertGreater(_center_color(icon).blue(), 200)

    def test_shipped_pack_loads(self) -> None:
        icons.configure_theme(None, name="MonoSlate-Dark")
        self.assertTrue(icons.active_pack()["enabled"])
        self.assertFalse(icons.category_icon("folder").isNull())


class PackCoverageCase(unittest.TestCase):
    """The shipped pack must cover every interface action the UI asks for."""

    def setUp(self) -> None:
        from nookfm.ui import icons

        self.icons = icons
        icons.configure_theme(icons.bundled_pack_dir(), name="MonoSlate-Dark")
        self.addCleanup(icons.configure_theme, icons.bundled_pack_dir(), name=icons.BUILTIN_PACK)

    def test_every_action_has_a_pack_icon(self) -> None:
        missing = [name for name in self.icons.ACTION_ICONS if self.icons.action_icon(name) is None]
        self.assertEqual(missing, [], f"pack lacks icons for: {missing}")

    def test_documented_gap_list_is_fully_present(self) -> None:
        import re
        from pathlib import Path

        doc = Path(__file__).resolve().parents[1] / "docs" / "ICON-PACK-GAPS.md"
        if not doc.is_file():
            self.skipTest("gap list not present")
        wanted = sorted(set(re.findall(r"`([a-z0-9][a-z0-9.+-]*\.svg)`", doc.read_text())))
        pack = self.icons.bundled_pack_dir() / "MonoSlate-Dark"
        have = {p.stem for p in pack.rglob("*.svg")}
        self.assertEqual([n for n in wanted if Path(n).stem not in have], [])

    def test_builtin_pack_falls_back_to_text(self) -> None:
        self.icons.configure_theme(self.icons.bundled_pack_dir(), name=self.icons.BUILTIN_PACK)
        self.assertIsNone(self.icons.action_icon("back"))
