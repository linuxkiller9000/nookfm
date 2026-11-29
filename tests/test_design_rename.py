"""Designs renamed in 2.3.1: Atlas -> Hearth, Jux -> Ember, Finder-style -> Alcove. Old saved choices keep working."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.core.application import NookCoreApp
from nookfm.design import presets as P
from nookfm.design.themes import PRESET_THEMES


class RenameTests(unittest.TestCase):
    def test_new_labels_and_stable_ids(self):
        labels = {p.preset_id: p.label for p in P.PRESETS}
        self.assertIn("Hearth", labels["atlas"])
        self.assertEqual(labels["jux"], "Ember")
        self.assertIn("Alcove", labels["finder"])
        blob = " ".join(p.label + p.description for p in P.PRESETS)
        for old in ("Atlas", "Jux", "Finder"):
            self.assertNotIn(old, blob)

    def test_old_theme_names_still_resolve(self):
        self.assertIn("Atlas Dark", PRESET_THEMES)
        self.assertIs(PRESET_THEMES["Atlas Dark"], PRESET_THEMES["Hearth Dark"])
        self.assertIs(PRESET_THEMES.get("Atlas Light"), PRESET_THEMES["Hearth Light"])
        self.assertNotIn("Atlas Dark", list(PRESET_THEMES.keys()))

    def test_saved_config_is_migrated(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name) / "s"
        core = NookCoreApp(base_dir_override=base, load_plugins=False)
        core.config.set("appearance.theme", "Atlas Light")
        core.config.set("design.backup", {"values": {"appearance.theme": "Atlas Dark"}})
        cfg = core.paths.config_file
        core2 = NookCoreApp(base_dir_override=base, load_plugins=False)
        self.assertEqual(core2.config.get("appearance.theme"), "Hearth Light")
        self.assertEqual(core2.config.get("design.backup")["values"]["appearance.theme"], "Hearth Dark")
        self.assertNotIn("Atlas", json.loads(cfg.read_text()).__repr__())

    def test_old_preset_id_still_applies(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        core = NookCoreApp(base_dir_override=Path(tmp.name) / "s", load_plugins=False)
        self.assertGreater(P.apply_preset(core.config, "jux"), 10)
        self.assertEqual(P.current_preset(core.config), "jux")


if __name__ == "__main__":
    unittest.main()
