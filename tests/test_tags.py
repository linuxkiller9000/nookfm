"""Tags and stars: storage, config fallback, counts, toggling."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import tags as tags_mod


class TagsCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-tags-"))
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.cfg = self.core.config
        self.file = self.base / "report.pdf"
        self.file.write_text("x", encoding="utf-8")
        self.other = self.base / "photo.jpg"
        self.other.write_text("y", encoding="utf-8")

    def test_add_and_read_back(self) -> None:
        tags_mod.set_tags(self.file, self.cfg, [])
        self.assertEqual(tags_mod.add_tag(self.file, self.cfg, "Work"), ["work"])
        self.assertEqual(tags_mod.get_tags(self.file, self.cfg), ["work"])

    def test_duplicates_and_junk_are_dropped(self) -> None:
        tags_mod.set_tags(self.file, self.cfg, [])
        tags_mod.add_tag(self.file, self.cfg, "work")
        tags_mod.add_tag(self.file, self.cfg, "WORK")
        tags_mod.add_tag(self.file, self.cfg, "  ")
        self.assertEqual(tags_mod.get_tags(self.file, self.cfg), ["work"])

    def test_remove_tag(self) -> None:
        tags_mod.set_tags(self.file, self.cfg, ["work", "2024"])
        tags_mod.remove_tag(self.file, self.cfg, "work")
        self.assertEqual(tags_mod.get_tags(self.file, self.cfg), ["2024"])

    def test_star_toggles(self) -> None:
        tags_mod.set_tags(self.file, self.cfg, [])
        self.assertTrue(tags_mod.toggle_star(self.file, self.cfg))
        self.assertTrue(tags_mod.is_starred(self.file, self.cfg))
        self.assertFalse(tags_mod.toggle_star(self.file, self.cfg))
        self.assertFalse(tags_mod.is_starred(self.file, self.cfg))

    def test_counts_and_lookup(self) -> None:
        tags_mod.set_tags(self.file, self.cfg, ["work", "urgent"])
        tags_mod.set_tags(self.other, self.cfg, ["work"])
        counts = tags_mod.all_tags(self.cfg)
        self.assertEqual(counts.get("work"), 2)
        self.assertEqual(counts.get("urgent"), 1)
        self.assertEqual(tags_mod.tagged_paths(self.cfg, "work"), [self.file, self.other])

    def test_parse_gio_stringv(self) -> None:
        self.assertEqual(tags_mod.parse_meta("[work, 2024]"), ["work", "2024"])
        self.assertEqual(tags_mod.parse_meta("work"), ["work"])
        self.assertEqual(tags_mod.parse_meta("[]"), [])


if __name__ == "__main__":
    unittest.main()
