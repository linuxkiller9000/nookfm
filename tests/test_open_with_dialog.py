"""Open With dialog: ordering, badges, filter, choice and remembering."""

from __future__ import annotations

import os
import unittest
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from nookfm.ui.dialogs.open_with import OpenWithDialog


@dataclass(frozen=True)
class FakeApp:
    desktop_id: str
    name: str
    exec_cmd: str
    icon: str
    mime_types: tuple
    terminal: bool
    desktop_file: Path


def app(name: str, mimes: tuple = ()) -> FakeApp:
    return FakeApp(f"{name.lower()}.desktop", name, name.lower(), name.lower(), mimes, False,
                   Path(f"/tmp/{name.lower()}.desktop"))


class OpenWithCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def make(self, **kwargs):
        apps = kwargs.pop("apps", [app("Zed", ("text/plain",)), app("Mousepad"), app("Gimp", ("image/png",))])
        return OpenWithDialog(None, apps, **kwargs)

    def labels(self, dialog) -> list[str]:
        return [dialog.list.item(r).text() for r in range(dialog.list.count())]

    def test_recommended_apps_come_first_and_are_tagged(self) -> None:
        dlg = self.make(mime="text/plain", targets=[Path("/tmp/a.txt")])
        labels = self.labels(dlg)
        self.assertTrue(labels[0].startswith("Zed"))
        self.assertIn("recommended", labels[0])
        self.assertIn("Gimp", " ".join(labels[1:]))

    def test_default_is_marked(self) -> None:
        dlg = self.make(mime="text/plain", default_id="mousepad.desktop")
        self.assertIn("[default]", " ".join(self.labels(dlg)))

    def test_search_filters_the_list(self) -> None:
        dlg = self.make(mime="text/plain")
        dlg.search.setText("gim")
        visible = [t for r, t in enumerate(self.labels(dlg)) if not dlg.list.item(r).isHidden()]
        self.assertEqual(len(visible), 1)
        self.assertIn("Gimp", visible[0])

    def test_choosing_returns_the_app_and_the_remember_flag(self) -> None:
        dlg = self.make(mime="text/plain")
        dlg.remember_box.setChecked(True)
        dlg.list.setCurrentRow(1)
        chosen = dlg.list.currentItem().data(Qt.ItemDataRole.UserRole)
        dlg._accept_current()
        self.assertEqual(dlg.chosen, chosen)
        self.assertTrue(dlg.remember_for_type)

    def test_set_as_default_marks_both_flags(self) -> None:
        dlg = self.make(mime="text/plain")
        dlg._set_default()
        self.assertTrue(dlg.set_as_default)
        self.assertIsNotNone(dlg.chosen)

    def test_no_mime_disables_set_default(self) -> None:
        dlg = self.make(mime="")
        self.assertFalse(dlg.default_btn.isEnabled())


if __name__ == "__main__":
    unittest.main()
