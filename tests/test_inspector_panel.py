"""Right panel: content fits the panel at any width, and the sections and buttons come from settings."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from nookfm.core.application import NookCoreApp
from nookfm.ui import inspector_layout as IL
from nookfm.ui.inspector import InspectorSidebar


def _spin(app, secs=0.5):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class InspectorPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        self.d = self.root / "d"
        self.d.mkdir()
        self.panel = InspectorSidebar(self.core)

    def tearDown(self):
        self.panel.close()
        self.tmp.cleanup()

    def _overflow(self, width):
        self.panel.resize(width, 640)
        self.panel.show()
        _spin(self.app, 0.3)
        host = self.panel._overview_scroll.widget()
        vp = self.panel._overview_scroll.viewport().width()
        bad = []
        for c in host.findChildren(QWidget):
            if c.isVisible() and c.mapTo(host, c.rect().topLeft()).x() + c.width() > vp + 1:
                bad.append((type(c).__name__, c.width(), vp))
        return bad

    def _inspect(self, path):
        self.panel.inspect_selection([self.core.browser.stat_entry(path)], immediate=True)
        _spin(self.app, 1.0)

    def test_huge_image_and_long_name_fit_at_every_width(self):
        big = self.d / ("long_name_without_spaces_" * 6 + ".png")
        Image.new("RGB", (6000, 4000), (200, 60, 90)).save(big)
        self._inspect(big)
        for w in (220, 290, 420, 700):
            self.assertEqual(self._overflow(w), [], w)
            pix = self.panel._preview_img.pixmap()
            if self.panel._preview_img.isVisible() and pix is not None and not pix.isNull():
                self.assertLessEqual(pix.width(), self.panel._content_width())
                self.assertLessEqual(pix.height(), self.panel._preview_h)

    def test_long_text_wraps_and_is_height_limited(self):
        f = self.d / "long.txt"
        f.write_text("x" * 600 + "\n" + "lorem ipsum " * 400)
        self._inspect(f)
        self.assertLessEqual(self.panel._preview_text.maximumHeight(), 240)
        for w in (220, 420):
            self.assertEqual(self._overflow(w), [], w)

    def test_image_rescales_when_panel_is_resized(self):
        big = self.d / "p.png"
        Image.new("RGB", (4000, 1000), (1, 2, 3)).save(big)
        self.panel.resize(300, 640)
        self.panel.show()
        self._inspect(big)
        self.panel.resize(220, 640)
        _spin(self.app, 0.2)
        narrow = self.panel._preview_img.pixmap().width()
        self.panel.resize(500, 640)
        _spin(self.app, 0.2)
        wide = self.panel._preview_img.pixmap().width()
        self.assertLess(narrow, wide)

    def test_default_actions_and_columns_reflow(self):
        labels = [b.text() for b, _i in self.panel._action_buttons]
        self.assertEqual(labels, ["Open", "Copy", "Cut", "Delete", "Convert", "Hashes", "Props"])
        self.panel.resize(220, 640)
        self.panel.show()
        _spin(self.app, 0.2)
        cols_narrow = max(self.panel._actions_grid.getItemPosition(i)[1] for i in range(self.panel._actions_grid.count())) + 1
        self.core.config.set("inspector.action_columns", 6)
        self.panel.resize(700, 640)
        self.panel.apply_panel_layout()
        _spin(self.app, 0.2)
        cols_wide = max(self.panel._actions_grid.getItemPosition(i)[1] for i in range(self.panel._actions_grid.count())) + 1
        self.assertLessEqual(cols_narrow, 3)
        self.assertGreater(cols_wide, cols_narrow)

    def test_custom_buttons_order_and_remove(self):
        items = IL.default_actions()[:2]
        items.append({"id": "x1", "kind": "builtin", "action": "rename", "label": "Rename"})
        items.append({"id": "x2", "kind": "command", "action": "command", "label": "Echo", "command": "echo {file}"})
        items.append({"id": "x3", "kind": "custom", "action": "Mine", "name": "Mine", "label": "Mine"})
        items.reverse()
        IL.save_actions(self.core.config, items)
        self.panel.apply_panel_layout()
        self.assertEqual([b.text() for b, _i in self.panel._action_buttons], ["Mine", "Echo", "Rename", "Copy", "Open"])
        self.panel._remove_action("x2")
        self.assertEqual([b.text() for b, _i in self.panel._action_buttons], ["Mine", "Rename", "Copy", "Open"])

    def test_buttons_emit_the_right_things(self):
        f = self.d / "a.txt"
        f.write_text("hi")
        self._inspect(f)
        got = []
        self.panel.builtin_action_requested.connect(lambda a, p: got.append(("b", a)))
        self.panel.custom_command_requested.connect(lambda d, p: got.append(("c", d["command"])))
        self.panel.custom_action_requested.connect(lambda n, p: got.append(("u", n)))
        self.panel.copy_requested.connect(lambda p: got.append(("copy", len(p))))
        for it in (
            {"kind": "builtin", "action": "rename"},
            {"kind": "command", "action": "command", "command": "ls"},
            {"kind": "custom", "action": "Mine", "name": "Mine"},
            {"kind": "core", "action": "copy"},
        ):
            self.panel._trigger_action(it)
        self.assertEqual(got, [("b", "rename"), ("c", "ls"), ("u", "Mine"), ("copy", 1)])

    def test_sections_order_and_hide(self):
        self.core.config.set(IL.KEY_ORDER, ["details", "preview"])
        self.core.config.set(IL.KEY_HIDDEN, ["actions", "extra"])
        self.panel.apply_panel_layout()
        self.panel.show()
        _spin(self.app, 0.2)
        lay = self.panel._sections_lay
        order = [lay.itemAt(i).widget() for i in range(lay.count())]
        self.assertIs(order[0], self.panel._meta_card)
        self.assertIs(order[1], self.panel._preview_frame)
        self.assertFalse(self.panel._actions_host.isVisible())
        self.assertFalse(self.panel._extra_lbl.isVisible())
        self.assertTrue(self.panel._title_host.isVisible())

    def test_legacy_pinned_shortcuts_still_show_and_plus_can_hide(self):
        self.core.config.set("sidebars.overview_shortcuts", [{"id": "o1", "kind": "builtin", "label": "Zip", "action": "compress_zip"}])
        self.panel.apply_panel_layout()
        self.assertIn("Zip", [b.text() for b, _i in self.panel._action_buttons])
        self.assertIsNotNone(self.panel._plus_btn)
        self.core.config.set("inspector.show_add_button", False)
        self.panel.apply_panel_layout()
        self.assertIsNone(self.panel._plus_btn)

    def test_soft_wrap_adds_breaks_not_text(self):
        long = "a" * 60 + "/b_c-d.e"
        self.assertEqual(IL.soft_wrap(long).replace("\u200b", ""), long)
        self.assertIn("\u200b", IL.soft_wrap(long))

    def test_layout_keys_are_in_saved_layouts(self):
        from nookfm.ui.layout_editor import LAYOUT_KEY_SET

        for key, _d in IL.LAYOUT_DEFAULTS:
            self.assertIn(key, LAYOUT_KEY_SET)


if __name__ == "__main__":
    unittest.main()
