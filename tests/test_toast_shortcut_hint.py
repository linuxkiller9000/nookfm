"""Toasts can name the shortcut that triggered them (opt-in)."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.design.components import NiceToast


class TestToastHint(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_off_by_default(self) -> None:
        t = NiceToast()
        t.note_shortcut("Del")
        t.show_message("Moved to Trash")
        self.assertNotIn("Del", t._label.text())

    def test_on_appends_key_only_right_after_a_key_press(self) -> None:
        t = NiceToast()
        t.shortcut_hint_enabled = True
        t.note_shortcut("Del")
        t.show_message("Moved to Trash")
        self.assertTrue(t._label.text().endswith("(Del)"))
        t._last_key_at -= 5
        t.show_message("Another")
        self.assertNotIn("(Del)", t._label.text())


if __name__ == "__main__":
    unittest.main()
