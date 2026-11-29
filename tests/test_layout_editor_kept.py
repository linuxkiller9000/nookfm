from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.design import presets


class Kept(unittest.TestCase):
    def test_every_preset_keeps_layout_editor(self):
        for p in presets.PRESETS:
            el = p.values.get("appearance.topbar_elements")
            if el:
                self.assertTrue(el.get("layout_editor"), p.preset_id)

    def test_migration_restores_hidden_button_once(self):
        with tempfile.TemporaryDirectory() as d:
            paths = AppPaths.resolve(base_override=Path(d) / "app")
            paths.ensure_dirs()
            cfg = ConfigManager(paths, EventBus())
            cfg.load()
            cfg.set("appearance.topbar_elements", {"layout_editor": False, "search": True})
            raw = json.loads(Path(cfg._paths.config_file).read_text()) if hasattr(cfg._paths, "config_file") else None
            cfg2 = ConfigManager(paths, EventBus())
            cfg2.load()
            # flag already set by first load: the user's later choice is respected
            self.assertFalse(cfg2.get("appearance.topbar_elements.layout_editor"))


if __name__ == "__main__":
    unittest.main()
