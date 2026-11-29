"""A .url file opens in the Nook browser, the preview never plays on its own, and mpv never opens its own window."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.config import default_config
from nookfm.previews import media_engine
from nookfm.ui.main_window import MainWindow
from nookfm.ui.media_player import SideViewMediaPlayer


def _spin(s=0.4):
    end = time.time() + s
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


class LinkOpenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _win(self):
        tmp = Path(tempfile.mkdtemp(prefix="nookfm-link-"))
        (tmp / "site.url").write_text("[InternetShortcut]\nURL=https://example.com/a\n")
        core = NookCoreApp(base_dir_override=tmp / "state", load_plugins=False)
        win = MainWindow(core, start_path=tmp)
        self.addCleanup(win.close)
        _spin(0.6)
        return win, tmp

    def test_defaults(self):
        cfg = default_config()
        self.assertEqual(cfg["browser"]["link_open"], "nook")
        self.assertTrue(cfg["browser"]["block_autoplay"])
        self.assertFalse(cfg["media"]["autoplay"])
        self.assertTrue(cfg["media"]["stop_on_leave"])

    def test_url_file_goes_to_nook_browser(self):
        win, tmp = self._win()
        with mock.patch.object(win, "open_web_address") as web, mock.patch.object(win, "_open_url") as ext:
            win._open_path(tmp / "site.url")
        web.assert_called_once_with("https://example.com/a")
        ext.assert_not_called()

    def test_setting_external_and_button(self):
        win, tmp = self._win()
        win._core.config.set("browser.link_open", "external")
        with mock.patch.object(win, "open_web_address") as web, mock.patch.object(win, "_open_url") as ext:
            win._open_path(tmp / "site.url")
        ext.assert_called_once()
        web.assert_not_called()
        win._core.config.set("browser.link_open", "nook")
        with mock.patch.object(win, "open_web_address") as web, mock.patch.object(win, "_open_url") as ext:
            win.open_link_external(tmp / "site.url")
        ext.assert_called_once_with("https://example.com/a")
        web.assert_not_called()

    def test_preview_card_has_external_button(self):
        win, tmp = self._win()
        entry = win._core.browser.stat_entry(tmp / "site.url")
        win.inspector.inspect_entry(entry, immediate=True)
        _spin(0.5)
        self.assertTrue(hasattr(win.inspector, "_link_ext_btn"))
        got = []
        win.inspector.open_link_external_requested.connect(got.append)
        win.inspector._current_entry = entry
        win.inspector._link_ext_btn.click()
        self.assertEqual(got, [tmp / "site.url"])


class PlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_no_mpv_window_off_x11(self):
        p = SideViewMediaPlayer(compact=True)
        p._current_path = Path("/tmp/x.mp4")
        with mock.patch("nookfm.ui.media_player.can_embed_video", return_value=False), \
                mock.patch.object(p, "_ensure_mpv") as ens:
            self.assertFalse(p._start_mpv(with_video=True))
        ens.assert_not_called()

    def test_wayland_is_not_embeddable(self):
        with mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "wayland"}):
            self.assertFalse(media_engine.can_embed_video())
        with mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "xcb"}):
            self.assertTrue(media_engine.can_embed_video())

    def test_hiding_stops_playback(self):
        p = SideViewMediaPlayer(compact=True)
        p.show()
        p._playing = True
        with mock.patch.object(p, "stop_playback") as stop:
            p.hide()
        stop.assert_called_once()
        p.apply_prefs(stop_on_leave=False)
        p.show()
        p._playing = True
        with mock.patch.object(p, "stop_playback") as stop:
            p.hide()
        stop.assert_not_called()

    def test_external_launch_stops_preview(self):
        p = SideViewMediaPlayer(compact=True)
        p._current_path = Path("/tmp/x.mp4")
        with mock.patch.object(p, "pause_playback") as pause, mock.patch("shutil.which", return_value=None):
            p._launch_external_player()
        pause.assert_called_once()


if __name__ == "__main__":
    unittest.main()
