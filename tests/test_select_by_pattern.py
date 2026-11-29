"""Select by Pattern: glob matching and the shortcut being registered."""

import unittest

from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.ui.file_view import FileAreaWidget


class TestPattern(unittest.TestCase):
    def test_globs_are_case_insensitive_and_can_be_combined(self) -> None:
        names = ["a.PNG", "b.jpg", "notes.txt", "IMG_2024.png"]
        self.assertEqual(FileAreaWidget.names_matching(names, "*.png"), [0, 3])
        self.assertEqual(FileAreaWidget.names_matching(names, "*.png *.jpg"), [0, 1, 3])
        self.assertEqual(FileAreaWidget.names_matching(names, "img_20??.*"), [3])
        self.assertEqual(FileAreaWidget.names_matching(names, ""), [])
        self.assertEqual(FileAreaWidget.names_matching(names, "*.zip"), [])

    def test_shortcut_exists_and_is_unique(self) -> None:
        key = DEFAULT_SHORTCUTS["select_pattern"]
        owners = [k for k, v in DEFAULT_SHORTCUTS.items() if v == key]
        self.assertEqual(owners, ["select_pattern"])


if __name__ == "__main__":
    unittest.main()
