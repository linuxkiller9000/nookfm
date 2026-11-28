"""Video/audio playback in the preview panel and quick look."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.core.config import default_config
from nookfm.settings.pages.feature_pages import build_media_page
from nookfm.ui.glyphs import glyph
from nookfm.ui.media_player import SideViewMediaPlayer


def _make_video(path: Path, seconds: int = 3) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    try:
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", f"testsrc=size=160x120:rate=10:duration={seconds}",
                "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        return path.is_file() and path.stat().st_size > 0
    except Exception:
        return False


class TestMediaSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-media-"))
        cls.core = NookCoreApp(base_dir_override=cls.tmp / "state", load_plugins=False)

    def test_defaults_cover_playback(self) -> None:
        media = default_config()["media"]
        for key in ("autoplay", "quick_look_autoplay", "volume", "muted", "loop", "video_backend"):
            self.assertIn(key, media)
        self.assertFalse(media["autoplay"])
        self.assertEqual(media["volume"], 75)

    def test_media_page_writes_settings(self) -> None:
        page = build_media_page(self.core, None)
        self.assertIsNotNone(page)
        from PySide6.QtWidgets import QCheckBox, QComboBox, QSpinBox

        boxes = page.findChildren(QCheckBox)
        self.assertTrue(boxes, "media page has checkboxes")
        target = boxes[0]
        before = self.core.config.get("media.autoplay", False)
        target.setChecked(not before)
        self.assertEqual(bool(self.core.config.get("media.autoplay", False)), not before)
        target.setChecked(before)

        spin = page.findChildren(QSpinBox)
        self.assertTrue(spin)
        spin[0].setValue(42)
        self.assertEqual(int(self.core.config.get("media.volume", 0)), 42)
        combo = page.findChildren(QComboBox)
        self.assertTrue(combo)
        combo[0].setCurrentIndex(combo[0].findData("external"))
        self.assertEqual(str(self.core.config.get("media.video_backend", "")), "external")
        combo[0].setCurrentIndex(0)


class TestPlayerWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _player(self) -> SideViewMediaPlayer:
        p = SideViewMediaPlayer(compact=False)
        p.show()
        self.app.processEvents()
        self.addCleanup(p.deleteLater)
        return p

    def test_prefs_apply_to_controls(self) -> None:
        p = self._player()
        p.apply_prefs(volume=30, loop=True, muted=True, backend="external")
        self.assertEqual(p._vol_slider.value(), 30)
        self.assertTrue(p._btn_loop.isChecked())
        # Either the pack icon or the word, depending on which icon themes are installed.
        self.assertTrue(p._btn_mute.text() == glyph("mute", "Mute") or not p._btn_mute.icon().isNull())
        self.assertEqual(p._pref_backend, "external")

    def test_keyboard_seek_and_volume(self) -> None:
        p = self._player()
        p._duration_ms = 60_000
        p._seek_slider.setRange(0, 60_000)
        p._seek_slider.setValue(20_000)
        p._current_pos_ms = 20_000
        p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(p._seek_slider.value(), 25_000)
        p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier))
        self.assertEqual(p._seek_slider.value(), 0)

        vol_before = p._vol_slider.value()
        p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(p._vol_slider.value(), max(0, vol_before - 5))

    def test_loop_button_updates_pref(self) -> None:
        p = self._player()
        p._btn_loop.setChecked(True)
        self.assertTrue(p._pref_loop)


class TestRealPlayback(unittest.TestCase):
    """Plays a generated clip through QtMultimedia. Skipped when ffmpeg is missing."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-play-"))
        cls.video = cls.tmp / "clip.mp4"
        cls.has_video = _make_video(cls.video)

    def test_video_actually_decodes_and_advances(self) -> None:
        if not self.has_video:
            self.skipTest("ffmpeg not available to build a test clip")
        p = SideViewMediaPlayer(compact=False)
        p.show()
        self.addCleanup(p.deleteLater)
        p.load_media(self.video, is_video=True, duration_sec=3.0)
        p.toggle_play()
        self.app.processEvents()
        self.assertIsNotNone(p._qt_player, "QtMultimedia player was created")
        self.assertIsNotNone(p._video_widget, "a video surface was created")

        deadline = time.time() + 5
        while time.time() < deadline and p._qt_player.position() <= 0:
            self.app.processEvents()
            time.sleep(0.05)
        self.assertGreater(p._qt_player.position(), 0, "playback advanced past the first frame")
        self.assertTrue(p._qt_player.hasVideo())
        p.stop_playback()
        p.stop_and_release(release_audio=True)
