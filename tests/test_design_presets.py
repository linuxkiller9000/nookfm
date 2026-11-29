"""Design presets: whole looks as plain settings, reversible, and the Settings window follows."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design import presets as P
from nookfm.ui.layout_editor import LAYOUT_KEY_SET


class DesignPresetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.core = NookCoreApp(base_dir_override=Path(self.tmp.name), load_plugins=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_presets_registered_and_default_is_atlas_dark(self):
        self.assertEqual(P.preset_ids(), ["atlas", "jux", "finder", "thunar", "dolphin", "explorer", "mix", "compact_rail"])
        self.assertEqual(P.current_preset(self.core.config), "atlas")
        self.assertEqual(self.core.config.get("appearance.theme"), "Hearth Dark")

    def test_every_preset_uses_only_known_themes_and_real_keys(self):
        from nookfm.design.themes import PRESET_THEMES

        for pr in P.PRESETS:
            self.assertIn(pr.values["appearance.theme"], PRESET_THEMES, pr.preset_id)
            for key in pr.values:
                if key == "inspector.actions":  # None means the full default action set
                    continue
                self.assertIsNot(self.core.config.get(key, "__missing__"), None, key)
            self.assertIn(pr.values["files.default_view"], {"grid", "detailed", "compact", "gallery", "column", "tree"})

    def test_apply_writes_values_and_restore_returns_them(self):
        cfg = self.core.config
        cfg.set("appearance.density", "compact")
        cfg.set("files.default_view", "tree")
        n = P.apply_preset(cfg, "jux")
        self.assertGreater(n, 10)
        self.assertEqual(cfg.get("appearance.density"), "spacious")
        self.assertEqual(cfg.get("files.default_view"), "grid")
        self.assertEqual(P.current_preset(cfg), "jux")
        self.assertEqual(cfg.get("appearance.settings_variant"), "jux")
        self.assertTrue(P.has_backup(cfg))
        P.apply_preset(cfg, "finder")  # chained: backup keeps the user's own values
        P.restore_previous(cfg)
        self.assertEqual(cfg.get("appearance.density"), "compact")
        self.assertEqual(cfg.get("files.default_view"), "tree")
        self.assertEqual(P.current_preset(cfg), "atlas")
        self.assertFalse(P.has_backup(cfg))

    def test_unknown_preset_writes_nothing(self):
        self.assertEqual(P.apply_preset(self.core.config, "nope"), 0)
        self.assertEqual(P.current_preset(self.core.config), "atlas")

    def test_preset_keys_that_are_layout_keys_stay_editable_in_layout_editor(self):
        arrangement = {k for pr in P.PRESETS for k in pr.values if k in LAYOUT_KEY_SET}
        self.assertIn("files.default_view", arrangement)
        self.assertIn("appearance.layout", arrangement)

    def test_settings_window_follows_variant_and_search_still_works(self):
        from nookfm.settings.window import SettingsWindow

        for pid in P.preset_ids():
            P.apply_preset(self.core.config, pid)
            win = SettingsWindow(self.core)
            variant = P.get_preset(pid).settings
            self.assertEqual(win.property("_nookfm_settings_variant"), variant.variant_id)
            if variant.nav_position == "top":
                self.assertEqual(win._nav.height() or win._nav.maximumHeight(), 112)
            else:
                self.assertEqual(win._nav.width(), variant.nav_width)
            win._search_edit.setText("density")
            self.assertTrue(win._results_list.count() > 0, pid)
            win.close()

    def test_master_switch_keeps_plain_settings_window(self):
        from nookfm.settings.window import SettingsWindow

        P.apply_preset(self.core.config, "explorer")
        self.core.config.set("design.presets", False)
        win = SettingsWindow(self.core)
        self.assertEqual(win.property("_nookfm_settings_variant"), "atlas")
        self.assertEqual(win._nav.width(), 210)
        win.close()

    def test_corrupt_values_fall_back(self):
        self.core.config.set("appearance.design_preset", 123)
        self.core.config.set("appearance.settings_variant", ["x"])
        self.assertEqual(P.current_preset(self.core.config), "atlas")
        self.assertEqual(P.settings_variant(self.core.config).variant_id, "atlas")
        self.core.config.set("appearance.design_preset_backup", "junk")
        self.assertEqual(P.restore_previous(self.core.config), 0)


if __name__ == "__main__":
    unittest.main()


class TintIconTests(unittest.TestCase):
    def test_tint_icon_really_recolors(self):
        from PySide6.QtCore import QSize, Qt
        from PySide6.QtGui import QColor, QIcon, QImage, QPixmap

        from nookfm.design.parts import tint_icon

        QApplication.instance() or QApplication([])
        img = QImage(18, 18, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        img.setPixelColor(8, 8, QColor("#e6e8ec"))
        out = tint_icon(QIcon(QPixmap.fromImage(img)), "#1d1d1f", 18).pixmap(QSize(18, 18)).toImage()
        self.assertEqual(out.pixelColor(8, 8).name(), "#1d1d1f")
        self.assertEqual(out.pixelColor(2, 2).alpha(), 0)


class SidebarCurrentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_sidebar_marks_current_place_and_setting_turns_it_off(self):
        import tempfile as _t

        from nookfm.ui.navigation_sidebar import NavigationSidebar

        with _t.TemporaryDirectory() as tmp:
            core = NookCoreApp(base_dir_override=Path(tmp), load_plugins=False)
            sb = NavigationSidebar(core)
            home = Path.home()
            sb.mark_current(home)
            marked = [b for b in sb.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton) if b.property("current") == "true"]
            self.assertEqual(len(marked), 1)
            self.assertEqual(marked[0].property("nav_target"), str(home))
            sb.mark_current(Path("/nonexistent/zzz"))
            self.assertFalse([b for b in sb.findChildren(type(marked[0])) if b.property("current") == "true"])
            sb.mark_current(home, "trash")  # special views never match a folder
            self.assertFalse([b for b in sb.findChildren(type(marked[0])) if b.property("current") == "true"])
            core.config.set("sidebars.highlight_current", False)
            sb.mark_current(home)
            self.assertFalse([b for b in sb.findChildren(type(marked[0])) if b.property("current") == "true"])
            sb.cleanup()


class OverlayTests(unittest.TestCase):
    def test_rgba_and_overlays(self):
        import tempfile as _t

        from nookfm.design.presets import _rgba, apply_preset, files_overlay_qss, sidebar_overlay_qss

        self.assertEqual(_rgba("#3daee9", 0.2), "rgba(61,174,233,0.2)")
        self.assertEqual(_rgba("#fff", 0.5), "rgba(255,255,255,0.5)")
        self.assertTrue(_rgba("zzz", 0.5).startswith("rgba("))
        with _t.TemporaryDirectory() as tmp:
            QApplication.instance() or QApplication([])
            core = NookCoreApp(base_dir_override=Path(tmp), load_plugins=False)
            self.assertEqual(files_overlay_qss(core.config), "")
            self.assertEqual(sidebar_overlay_qss(core.config), "")
            for pid in ("jux", "finder", "thunar", "dolphin", "explorer", "mix"):
                apply_preset(core.config, pid)
                css = files_overlay_qss(core.config)
                self.assertIn("FileList::item:selected", css, pid)
                self.assertNotIn("#3daee933", css)
                self.assertIn("SidebarPanel", sidebar_overlay_qss(core.config), pid)
            core.config.set("design.presets", False)
            self.assertEqual(files_overlay_qss(core.config), "")
