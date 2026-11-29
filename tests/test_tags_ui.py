"""Tags and stars in the window: Tags column, sidebar section, tag views, settings."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import tags as tags_mod
from nookfm.ui.main_window import MainWindow


def pump(app, seconds: float = 0.6) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class TagsUiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-tagsui-"))
        self.work = self.base / "work"
        self.work.mkdir()
        (self.work / "alpha.txt").write_text("a", encoding="utf-8")
        (self.work / "beta.txt").write_text("b", encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.addCleanup(self.win.close)

    def entry(self, name: str):
        return next(e for e in self.win.file_area().model.entries() if e.name == name)

    def test_star_shows_in_the_tags_column(self) -> None:
        entry = self.entry("alpha.txt")
        self.win.toggle_star_entries([entry])
        pump(self.app)
        self.assertIn(tags_mod.STAR_TAG, self.win.file_area().model.tags_for(entry))

    def test_tagging_then_opening_the_tag_view_lists_it(self) -> None:
        self.win.add_tag_to_entries_named([self.entry("beta.txt")], "work")
        pump(self.app)
        self.win.open_special_view("tag:work")
        pump(self.app)
        self.assertEqual([e.name for e in self.win.file_area().model.entries()], ["beta.txt"])

    def test_starred_view(self) -> None:
        self.win.toggle_star_entries([self.entry("alpha.txt")])
        pump(self.app)
        self.win.open_special_view("starred")
        pump(self.app)
        self.assertEqual([e.name for e in self.win.file_area().model.entries()], ["alpha.txt"])
        self.assertIn("Starred", self.win._status_left.text())

    def test_empty_tag_view_explains_itself(self) -> None:
        self.win.open_special_view("tag:nothing")
        pump(self.app)
        self.assertIs(self.win.file_area()._stack.currentWidget(), self.win.file_area()._empty_state)
        self.assertIn("tagged", self.win.file_area()._empty_state.title_label.text().lower())

    def test_sidebar_has_a_tags_section_with_a_starred_row(self) -> None:
        self.win.add_tag_to_entries_named([self.entry("alpha.txt")], "urgent")
        self.win.refresh_sidebar()
        pump(self.app)
        section = self.win.sidebar._sections.get("tags")
        self.assertIsNotNone(section)
        labels = [b.text() for b in section.findChildren(QPushButton)]
        self.assertTrue(any("Starred" in text for text in labels))
        self.assertTrue(any("urgent" in text for text in labels))

    def test_setting_turns_the_column_off(self) -> None:
        entry = self.entry("alpha.txt")
        self.win.toggle_star_entries([entry])
        self.core.config.set("files.tags_enabled", False, save=False)
        self.assertEqual(self.win.file_area().model.tags_for(entry), "")


if __name__ == "__main__":
    unittest.main()
