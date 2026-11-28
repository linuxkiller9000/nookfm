"""Layout editor: snapshots are named settings, and only known arrangement keys travel."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.layout_editor import (
    LAYOUT_KEY_SET,
    apply_layout,
    apply_named_layout,
    capture_layout,
    default_layout,
    delete_layout,
    export_layout,
    import_layout,
    layout_names,
    save_layout,
)


class TestLayoutSnapshots(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-layout-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)

    def test_capture_then_apply_roundtrips(self) -> None:
        self.core.config.set("sidebars.left_width", 333)
        self.core.config.set("appearance.show_statusbar", False)
        snapshot = capture_layout(self.core.config)
        self.core.config.set("sidebars.left_width", 220)
        self.core.config.set("appearance.show_statusbar", True)
        applied = apply_layout(self.core.config, snapshot)
        self.assertEqual(applied, len(LAYOUT_KEY_SET))
        self.assertEqual(self.core.config.get("sidebars.left_width", 220), 333)
        self.assertFalse(self.core.config.get("appearance.show_statusbar", True))

    def test_unknown_keys_do_not_travel(self) -> None:
        applied = apply_layout(self.core.config, {"sidebars.left_width": 240, "appearance.theme": "Hacked", "evil": True})
        self.assertEqual(applied, 1)
        self.assertEqual(self.core.config.get("sidebars.left_width", 220), 240)
        self.assertNotEqual(self.core.config.get("appearance.theme", ""), "Hacked")

    def test_named_layouts_save_apply_and_delete(self) -> None:
        self.core.config.set("sidebars.left_width", 300)
        self.assertTrue(save_layout(self.core.config, "Wide left", capture_layout(self.core.config)))
        self.assertEqual(layout_names(self.core.config), ["Wide left"])
        self.core.config.set("sidebars.left_width", 220)
        self.assertGreater(apply_named_layout(self.core.config, "Wide left"), 0)
        self.assertEqual(self.core.config.get("sidebars.left_width", 220), 300)
        self.assertEqual(apply_named_layout(self.core.config, "Nope"), 0)
        self.assertTrue(delete_layout(self.core.config, "Wide left"))
        self.assertEqual(layout_names(self.core.config), [])

    def test_empty_names_and_snapshots_do_nothing(self) -> None:
        self.assertFalse(save_layout(self.core.config, "", capture_layout(self.core.config)))
        self.assertFalse(save_layout(self.core.config, "Empty", {}))
        self.assertFalse(delete_layout(self.core.config, "missing"))

    def test_export_import_roundtrip(self) -> None:
        snapshot = default_layout()
        target = self.tmp / "my-layout.json"
        self.assertTrue(export_layout(snapshot, target))
        loaded = import_layout(target)
        self.assertEqual(loaded, snapshot)

    def test_import_rejects_junk_and_strips_unknown_keys(self) -> None:
        bad = self.tmp / "junk.json"
        bad.write_text("not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            import_layout(bad)
        foreign = self.tmp / "foreign.json"
        foreign.write_text(json.dumps({"kind": "nookfm-layout", "layout": {"sidebars.left_width": 250, "password": "x"}}), encoding="utf-8")
        self.assertEqual(import_layout(foreign), {"sidebars.left_width": 250})
        empty = self.tmp / "empty.json"
        empty.write_text(json.dumps({"kind": "nookfm-layout", "layout": {"unknown": 1}}), encoding="utf-8")
        with self.assertRaises(ValueError):
            import_layout(empty)


class TestLayoutEditMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-layoutmode-"))
        self.work = self.base / "work"
        self.work.mkdir()
        (self.work / "a.txt").write_text("x")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = self._open()
        self.addCleanup(self.win.close)

    def _open(self):
        from nookfm.ui.main_window import MainWindow

        win = MainWindow(self.core, start_path=self.work)
        win.resize(1200, 760)
        win.show()
        end = time.time() + 0.5
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(0.01)
        return win

    def test_toggle_outlines_and_banner(self) -> None:
        self.assertTrue(self._win_banner_hidden())
        self.win.toggle_layout_edit_mode()
        self.assertFalse(self._win_banner_hidden())
        self.assertTrue(self.win.toolbar.property("layoutEdit"))
        self.assertTrue(self.win.inspector.property("layoutEdit"))
        self.assertIn("layoutEdit", self.win.styleSheet())
        self.win.toggle_layout_edit_mode()
        self.assertTrue(self._win_banner_hidden())
        self.assertEqual(self.win.styleSheet(), "")

    def _win_banner_hidden(self) -> bool:
        return self.win._layout_banner.isHidden()

    def test_toolbar_button_is_a_hideable_element(self) -> None:
        self.assertIn("layout_editor", self.win.toolbar._element_map)
        self.win.toolbar.apply_appearance_config({"layout_editor": False})
        self.assertTrue(self.win.toolbar.btn_layout_edit.isHidden())


if __name__ == "__main__":
    unittest.main()
