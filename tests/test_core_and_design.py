"""Unit tests for core config, XDG paths, EventBus, and nice-l design system."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths, parse_user_dirs
from nookfm.design.themes import PRESET_THEMES, ThemeManager, build_stylesheet
from nookfm.previews.mpv_backend import detect_mpv_capabilities
from nookfm.ui.dnd import can_drop_onto_directory, resolve_drop_operation
from nookfm.ui.shortcuts import detect_desktop_environment_label, resolve_shortcuts


class TestCoreAndDesign(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nookfm_test_core_")
        self.base = Path(self._tmp.name)
        self.paths = AppPaths.resolve(base_override=self.base)
        self.events = EventBus()
        self.config = ConfigManager(self.paths, self.events)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_config_persistence_and_export_import(self) -> None:
        received: list[dict] = []
        self.events.subscribe("config.changed", lambda _e, p: received.append(p))

        self.config.set("appearance.theme", "Graphite")
        self.config.set("files.show_hidden", True)
        self.assertTrue(received)

        reloaded = ConfigManager(self.paths, EventBus())
        self.assertEqual(reloaded.get("appearance.theme"), "Graphite")
        self.assertTrue(reloaded.get("files.show_hidden"))

        exp_file = self.base / "exported.json"
        reloaded.export_to(exp_file)
        reloaded.reset_to_defaults()
        self.assertEqual(reloaded.get("appearance.theme"), "Hearth Dark")

        reloaded.import_from(exp_file)
        self.assertEqual(reloaded.get("appearance.theme"), "Graphite")

    def test_nice_l_eight_distinct_themes_and_qss(self) -> None:
        self.assertGreaterEqual(len(PRESET_THEMES), 8)
        signatures = set()
        for name, tok in PRESET_THEMES.items():
            sig = (tok.colors.bg_window, tok.colors.accent, tok.colors.text_primary, tok.density, tok.radii.md)
            signatures.add(sig)
            qss = build_stylesheet(tok)
            self.assertIn(tok.colors.bg_window, qss)
            self.assertIn(tok.colors.accent, qss)
        # Every preset must genuinely differ visually
        self.assertEqual(len(signatures), len(PRESET_THEMES))

    def test_theme_manager_overrides_and_reduced_motion(self) -> None:
        tm = ThemeManager(self.config, self.events)
        self.config.set("appearance.accent_color", "#ff5500")
        self.config.set("appearance.reduced_motion", True)
        tok = tm.current_tokens()
        self.assertEqual(tok.colors.accent, "#ff5500")
        self.assertTrue(tok.animations.reduced_motion)
        self.assertEqual(tok.animations.normal_ms, 0)

        exp = self.base / "custom_theme.json"
        tm.save_custom_theme("My Custom")
        tm.export_theme(exp, "My Custom")
        self.assertIn("My Custom", tm.list_theme_names())

    def test_user_dirs_defaults(self) -> None:
        dirs = parse_user_dirs(self.base)
        self.assertEqual(dirs["HOME"], self.base)
        self.assertIn("DOWNLOAD", dirs)

    def test_dark_themes_qss_coverage_and_contrast(self) -> None:
        def _luma(hex_col: str) -> float:
            h = hex_col.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        dark_themes = [tok for tok in PRESET_THEMES.values() if tok.colors.is_dark]
        self.assertGreaterEqual(len(dark_themes), 5)
        for tok in dark_themes:
            qss = build_stylesheet(tok)
            self.assertIn("QScrollArea > QWidget > QWidget", qss)
            self.assertIn("QCheckBox::indicator", qss)
            self.assertIn("QTableCornerButton::section", qss)
            self.assertIn("QSlider::groove:horizontal", qss)
            # Ensure dark bg has significantly higher luminance for primary and muted text
            bg_l = _luma(tok.colors.bg_window)
            self.assertLess(bg_l, 45)
            self.assertGreater(_luma(tok.colors.text_primary) - bg_l, 150)
            self.assertGreater(_luma(tok.colors.text_muted) - bg_l, 95)

        class _DummyApp:
            def __init__(self) -> None:
                self.qss = ""

            def setStyle(self, _name: str) -> None:
                pass

            def setPalette(self, _pal) -> None:
                pass

            def setStyleSheet(self, qss: str) -> None:
                self.qss = qss

        tm = ThemeManager(self.config, self.events)
        dummy = _DummyApp()
        tm.apply_to_app(dummy)
        self.assertIn("QScrollArea", dummy.qss)

    def test_global_shortcuts_dnd_and_mpv_detection(self) -> None:
        resolved = resolve_shortcuts(
            configured={"search_alt": "Ctrl+S", "zoxide_jump": "Ctrl+J"},
            plugin_shortcuts=[("sample", "Ctrl+Alt+P", "Sample Action", lambda: None)],
        )
        by_id = {s.action_id: s for s in resolved}
        self.assertEqual(by_id["zoxide_jump"].sequence, "Ctrl+J")
        self.assertEqual(by_id["search_alt"].sequence, "Ctrl+S")
        self.assertEqual(by_id["search"].sequence, "Ctrl+F")
        self.assertEqual(by_id["shortcut_overlay"].sequence, "Ctrl+/")
        self.assertIn("plugin:sample:Ctrl+Alt+P", by_id)
        self.assertTrue(detect_desktop_environment_label())

        # D&D modifier rules and safety checks
        src_dir = self.base / "folder_a"
        child_dir = src_dir / "nested"
        dst_dir = self.base / "folder_b"
        child_dir.mkdir(parents=True)
        dst_dir.mkdir()
        sample_file = src_dir / "demo.txt"
        sample_file.write_text("dnd", encoding="utf-8")

        self.assertFalse(can_drop_onto_directory([src_dir], child_dir, "move"))
        self.assertFalse(can_drop_onto_directory([src_dir], src_dir, "copy"))
        self.assertFalse(can_drop_onto_directory([sample_file], src_dir, "move"))
        self.assertTrue(can_drop_onto_directory([sample_file], src_dir, "copy"))
        self.assertTrue(can_drop_onto_directory([sample_file], dst_dir, "move"))
        self.assertEqual(resolve_drop_operation(True, False, False, [sample_file], dst_dir), "copy")
        self.assertEqual(resolve_drop_operation(False, False, True, [sample_file], dst_dir), "symlink")
        self.assertEqual(resolve_drop_operation(False, False, False, [sample_file], dst_dir), "move")

        caps = detect_mpv_capabilities()
        self.assertIsInstance(caps.python_mpv, bool)
        self.assertIsInstance(caps.has_mpv, bool)
        self.assertTrue(caps.preferred_label)


if __name__ == "__main__":
    unittest.main()
