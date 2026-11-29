"""Settings stage changes until Apply, apply them in one batch, and keep the old instant mode."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.settings.staging import StagedConfig


class StagedConfigTests(unittest.TestCase):
    def setUp(self):
        QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.core = NookCoreApp(base_dir_override=Path(self.tmp.name), load_plugins=False)
        self.cfg = self.core.config
        self.staged = StagedConfig(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_is_staged_not_instant(self):
        self.assertFalse(self.cfg.get("settings.apply_instantly"))
        self.staged.set("appearance.density", "compact")
        self.assertEqual(self.staged.get("appearance.density"), "compact")
        self.assertEqual(self.cfg.get("appearance.density"), "comfortable")
        self.assertEqual(self.staged.pending_count(), 1)

    def test_apply_writes_all_keys_in_one_batch_and_one_save(self):
        events, ends = [], []
        self.core.events.subscribe("config.changed", lambda _e, p: events.append(p["key"]))
        self.core.events.subscribe("config.batch_end", lambda _e, p: ends.append(p))
        saves = []
        orig = self.cfg.save
        self.cfg.save = lambda: (saves.append(1), orig())[1]
        for i, key in enumerate(("appearance.density", "appearance.icon_size", "files.default_view", "files.show_hidden")):
            self.staged.set(key, {"appearance.density": "compact", "appearance.icon_size": 40, "files.default_view": "grid", "files.show_hidden": True}[key])
        ms = self.staged.apply()
        self.assertGreaterEqual(ms, 0)
        self.assertEqual(self.cfg.get("appearance.density"), "compact")
        self.assertEqual(self.cfg.get("files.default_view"), "grid")
        self.assertEqual(len(saves), 1)
        self.assertEqual(len(ends), 1)
        self.assertEqual(sorted(events), sorted(["appearance.density", "appearance.icon_size", "files.default_view", "files.show_hidden"]))
        self.assertEqual(self.staged.pending_count(), 0)

    def test_setting_back_to_saved_value_is_not_a_change(self):
        self.staged.set("appearance.density", "compact")
        self.staged.set("appearance.density", "comfortable")
        self.assertEqual(self.staged.pending_count(), 0)

    def test_revert_drops_changes(self):
        self.staged.set("appearance.density", "spacious")
        self.assertEqual(self.staged.revert(), 1)
        self.assertEqual(self.staged.get("appearance.density"), "comfortable")

    def test_instant_mode_is_the_old_behavior(self):
        self.cfg.set("settings.apply_instantly", True)
        self.staged.set("appearance.density", "compact")
        self.assertEqual(self.cfg.get("appearance.density"), "compact")
        self.assertEqual(self.staged.pending_count(), 0)

    def test_get_is_isolated_from_pending_mutation(self):
        self.staged.set("files.visible_columns", ["name", "size"])
        got = self.staged.get("files.visible_columns")
        got.append("zzz")
        self.assertEqual(self.staged.get("files.visible_columns"), ["name", "size"])

    def test_batch_saves_once_even_when_nested(self):
        saves = []
        orig = self.cfg.save
        self.cfg.save = lambda: (saves.append(1), orig())[1]
        with self.cfg.batch():
            with self.cfg.batch():
                self.cfg.set("appearance.density", "compact")
            self.cfg.set("appearance.icon_size", 44)
            self.assertEqual(saves, [])
        self.assertEqual(len(saves), 1)

    def test_exception_in_batch_still_saves_and_ends(self):
        ends = []
        self.core.events.subscribe("config.batch_end", lambda _e, p: ends.append(1))
        with self.assertRaises(RuntimeError):
            with self.cfg.batch():
                self.cfg.set("appearance.density", "compact")
                raise RuntimeError("boom")
        self.assertEqual(len(ends), 1)
        self.assertFalse(self.cfg.batching)


class SettingsWindowApplyTests(unittest.TestCase):
    def setUp(self):
        QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.core = NookCoreApp(base_dir_override=Path(self.tmp.name), load_plugins=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_window_stages_then_applies(self):
        from nookfm.settings.window import SettingsWindow

        win = SettingsWindow(self.core)
        self.assertFalse(win._btn_apply.isEnabled())
        win._staged.set("appearance.density", "compact")
        self.assertTrue(win._btn_apply.isEnabled())
        self.assertIn("Unsaved changes: 1", win._pending_label.text())
        self.assertEqual(self.core.config.get("appearance.density"), "comfortable")
        win._apply_pending()
        self.assertEqual(self.core.config.get("appearance.density"), "compact")
        self.assertIn("Applied in", win._pending_label.text())
        self.assertFalse(win._btn_apply.isEnabled())
        win._staged.revert()
        win.close()

    def test_revert_rebuilds_pages_and_search_still_works(self):
        from nookfm.settings.window import SettingsWindow

        win = SettingsWindow(self.core)
        win._staged.set("appearance.density", "spacious")
        win._revert_pending()
        self.assertEqual(win._staged.pending_count(), 0)
        win._search_edit.setText("density")
        self.assertTrue(win._results_list.count() > 0)
        win.close()

    def test_instant_checkbox_flushes_pending(self):
        from nookfm.settings.window import SettingsWindow

        win = SettingsWindow(self.core)
        win._staged.set("appearance.density", "compact")
        win._cb_instant.setChecked(True)
        self.assertEqual(self.core.config.get("appearance.density"), "compact")
        self.assertTrue(self.core.config.get("settings.apply_instantly"))
        win._staged.set("appearance.density", "spacious")
        self.assertEqual(self.core.config.get("appearance.density"), "spacious")
        win.close()


if __name__ == "__main__":
    unittest.main()
