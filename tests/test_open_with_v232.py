"""v2.3.2 Open With: hidden apps, show-all, custom commands, XDG dirs."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.filesystem import mime as mimemod
from nookfm.ui.dialogs.open_with import OpenWithDialog

DESKTOP = """[Desktop Entry]
Type=Application
Name={name}
Exec={exec}
NoDisplay={nd}
MimeType=image/png;
"""


class V232(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_custom_app_shape(self):
        a = mimemod.custom_app("imv-dir %f")
        self.assertTrue(mimemod.is_custom_app(a))
        self.assertEqual(a.exec_cmd, "imv-dir %f")

    def test_custom_launch_appends_file(self):
        a = mimemod.custom_app("imv-dir")
        with mock.patch.object(mimemod.subprocess, "Popen") as popen:
            m = mimemod.MimeService.__new__(mimemod.MimeService)
            self.assertTrue(m.launch_app(a, [Path("/tmp/x.png")]))
        self.assertEqual(popen.call_args[0][0], ["imv-dir", "/tmp/x.png"])

    def test_application_dirs_follow_xdg(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_DIRS": "/opt/a:/opt/b"}):
            dirs = mimemod.application_dirs()
        self.assertIn(Path("/opt/a/applications"), dirs)
        self.assertIn(Path("/var/lib/flatpak/exports/share/applications"), dirs)

    def test_hidden_apps_found(self):
        with tempfile.TemporaryDirectory() as d:
            ap = Path(d) / "applications"
            ap.mkdir()
            (ap / "imv-dir.desktop").write_text(DESKTOP.format(name="imv (dir)", exec="imv-dir %f", nd="true"))
            m = mimemod.MimeService.__new__(mimemod.MimeService)
            m._apps_cache = []
            m._all_apps_cache = None
            with mock.patch.object(mimemod, "application_dirs", return_value=[ap]):
                apps = m.list_all_applications()
            self.assertEqual([a.name for a in apps], ["imv (dir)"])
            self.assertTrue(apps[0].hidden)

    def test_dialog_show_all_and_custom(self):
        a = mimemod.custom_app("x")  # takes no placeholder, no mime: hidden until show-all
        import dataclasses
        plain = dataclasses.replace(a, desktop_id="tool.desktop", name="Tool", exec_cmd="tool")
        dlg = OpenWithDialog(None, [plain], mime="image/png", custom_commands=["imv-dir %f"])
        self.assertTrue(dlg.list.count() >= 1)
        dlg.show_all_box.setChecked(True)
        names = [dlg.list.item(i).text() for i in range(dlg.list.count())]
        self.assertTrue(any("Tool" in n for n in names))
        self.assertTrue(any(n == "imv-dir %f" for n in names))
        dlg.custom_edit.setText("imv %f")
        dlg._accept_custom()
        self.assertEqual(dlg.chosen.exec_cmd, "imv %f")


if __name__ == "__main__":
    unittest.main()
