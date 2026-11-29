from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.design import presets
from nookfm.design.themes import PRESET_THEMES


class Variants(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        paths = AppPaths.resolve(base_override=Path(self.tmp.name) / "app")
        paths.ensure_dirs()
        self.cfg = ConfigManager(paths, EventBus())
        self.cfg.load()

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_preset_has_valid_variants(self):
        for p in presets.PRESETS:
            for vid, _label in presets.variant_choices():
                vals = presets.variant_values(p.preset_id, vid)
                self.assertIn(vals["appearance.theme"], PRESET_THEMES, (p.preset_id, vid))

    def test_apply_variant_and_reset_on_preset(self):
        presets.apply_preset(self.cfg, "jux")
        self.assertEqual(presets.apply_variant(self.cfg, "green"), 2)
        self.assertEqual(self.cfg.get("appearance.accent_color"), "#3fb27f")
        self.assertEqual(self.cfg.get("appearance.design_variant"), "green")
        presets.apply_variant(self.cfg, "light")
        self.assertEqual(self.cfg.get("appearance.theme"), "Hearth Light")
        presets.apply_preset(self.cfg, "atlas")
        self.assertEqual(self.cfg.get("appearance.design_variant"), "default")

    def test_unknown_variant_writes_nothing(self):
        self.assertEqual(presets.apply_variant(self.cfg, "nope"), 0)


if __name__ == "__main__":
    unittest.main()


class VariantSync(unittest.TestCase):
    def test_restore_resets_variant(self):
        with tempfile.TemporaryDirectory() as d:
            paths = AppPaths.resolve(base_override=Path(d) / "app")
            paths.ensure_dirs()
            cfg = ConfigManager(paths, EventBus())
            cfg.load()
            presets.apply_preset(cfg, "jux")
            presets.apply_variant(cfg, "rose")
            presets.restore_previous(cfg)
            self.assertEqual(cfg.get("appearance.design_variant"), "default")
