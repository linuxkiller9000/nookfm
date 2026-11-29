"""The file area and its pane frame take their look from the registry."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.design.parts import ATLAS, CLASSIC, set_part_style
from nookfm.ui.file_view import FileAreaWidget
from nookfm.ui.split_pane import SplitPaneWidget


class TestFilesLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-fileslook-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)
        self.core.config.set("appearance.theme", "Hearth Dark")
        self.area = FileAreaWidget(self.core)
        self.pane = SplitPaneWidget(self.core, "primary", "Pane 1")

    def tearDown(self) -> None:
        self.area.cleanup()
        self.area.deleteLater()
        self.pane.cleanup()
        self.pane.deleteLater()

    def test_atlas_file_area_is_flat_and_dark(self) -> None:
        self.area.apply_look(self.core.config)
        self.assertEqual(self.area.objectName(), "FileArea")
        sheet = self.area.styleSheet()
        self.assertIn("#1c1c1b", sheet)
        self.assertNotIn("#ffffff", sheet)
        self.assertFalse(self.area._detail_view.alternatingRowColors())
        self.assertEqual(self.area._detail_view.objectName(), "FileList")
        self.assertEqual(self.area._grid_view.objectName(), "FileGrid")

    def test_classic_restores_the_old_list(self) -> None:
        set_part_style(self.core.config, "files", ATLAS)
        self.area.apply_look(self.core.config)
        set_part_style(self.core.config, "files", CLASSIC)
        self.area.apply_look(self.core.config)
        self.assertEqual(self.area.objectName(), "")
        self.assertEqual(self.area.styleSheet(), "")
        self.assertTrue(self.area._detail_view.alternatingRowColors())

    def test_one_pane_gets_no_ring_in_atlas(self) -> None:
        self.pane.apply_look(self.core.config)
        self.assertNotIn(self.core.config.get("appearance.accent_color", "") or "#6f9bff", self.pane.styleSheet())
        self.assertIn("#2c2c2a", self.pane.styleSheet())

    def test_split_view_rings_the_active_pane_only(self) -> None:
        self.pane.apply_look(self.core.config)
        self.pane.set_header_visible(True)
        self.pane.set_active(True)
        sheet = self.pane.styleSheet()
        self.assertIn("border: 1px solid #6f9bff", sheet)

    def test_classic_pane_keeps_theme_styling(self) -> None:
        set_part_style(self.core.config, "files", CLASSIC)
        self.pane.apply_look(self.core.config)
        self.assertEqual(self.pane.styleSheet(), "")


if __name__ == "__main__":
    unittest.main()
