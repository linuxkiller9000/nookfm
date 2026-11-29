"""A hand-edited or imported config with a section of the wrong type must not break settings."""

import json
import tempfile
import unittest
from pathlib import Path

from nookfm.core.application import NookCoreApp
from nookfm.core.config import _deep_merge, default_config


class TestBadSections(unittest.TestCase):
    def test_merge_keeps_defaults_for_wrong_type_sections(self) -> None:
        merged = _deep_merge(default_config(), {"files": "oops", "design": [1], "general": {"click_mode": "single"}})
        self.assertIsInstance(merged["files"], dict)
        self.assertIsInstance(merged["design"], dict)
        self.assertEqual(merged["general"]["click_mode"], "single")

    def test_import_with_wrong_type_section_still_lets_settings_be_saved(self) -> None:
        d = Path(tempfile.mkdtemp())
        core = NookCoreApp(base_dir_override=d / "s", load_plugins=False)
        f = d / "in.json"
        f.write_text(json.dumps({"files": "oops", "design": 7}))
        core.config.import_from(f)
        core.config.set("files.density", "compact")
        core.config.set("design.thick_seek", True)
        self.assertEqual(core.config.get("files.density"), "compact")
        self.assertTrue(core.config.get("design.thick_seek"))


if __name__ == "__main__":
    unittest.main()
