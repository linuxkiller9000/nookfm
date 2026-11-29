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
        from PySide6.QtGui import QGuiApplication

        with mock.patch.object(QGuiApplication, "platformName", return_value="wayland"):
            self.assertFalse(media_engine.can_embed_video())
        with mock.patch.object(QGuiApplication, "platformName", return_value="xcb"):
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


class OnePlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_hub_stops_the_other_player(self):
        from nookfm.previews import playback_hub

        class P:
            def __init__(self):
                self.stopped = 0

            def pause_for_other(self):
                self.stopped += 1

        a, b = P(), P()
        playback_hub.claim(a)
        playback_hub.claim(b)
        self.assertEqual(a.stopped, 1)
        self.assertEqual(b.stopped, 0)
        playback_hub.stop_all()
        self.assertEqual(b.stopped, 1)

    def test_previews_do_not_use_mpv_by_default(self):
        p = SideViewMediaPlayer(compact=True)
        p.apply_prefs(backend="mpv")
        with mock.patch("nookfm.ui.media_player.resolve_backend", return_value="mpv"):
            self.assertEqual(p._engine(), "qt")
            p.apply_prefs(preview_mpv=True)
            self.assertEqual(p._engine(), "mpv")

    def test_mpv_session_cap_reuses_one_per_kind(self):
        a = SideViewMediaPlayer(compact=True)
        b = SideViewMediaPlayer(compact=True)
        for p in (a, b):
            p.apply_prefs(backend="mpv", preview_mpv=True, mpv_cap=True)
        released = []
        a.release_mpv = lambda: released.append("a")
        with mock.patch("nookfm.ui.media_player.MpvPlayback") as mp:
            a._ensure_mpv(False)
            b._ensure_mpv(False)
        self.assertEqual(released, ["a"])
        self.assertEqual(mp.call_count, 2)

    def test_mpv_never_opens_its_own_window(self):
        from nookfm.previews.mpv_backend import MpvIpcClient

        c = MpvIpcClient("/usr/bin/mpv", win_id=None)
        with mock.patch("subprocess.Popen") as popen:
            self.assertFalse(c.ensure_started(is_video=True))
        popen.assert_not_called()

    def test_video_surface_paints_frames(self):
        from PySide6.QtGui import QColor, QImage
        from nookfm.ui.media_player import VideoSurface

        v = VideoSurface()
        v.resize(100, 80)
        v.show()
        img = QImage(100, 80, QImage.Format.Format_RGB32)
        img.fill(QColor("#ff0000"))
        v._image = img
        px = v.grab().toImage().pixelColor(50, 40)
        self.assertEqual(px.red(), 255)
