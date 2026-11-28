"""mpv-first playback: engine choice, subtitles, folder stepping, settings."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDoubleSpinBox

from nookfm.core.application import NookCoreApp
from nookfm.core.config import default_config
from nookfm.previews.media_engine import (
    MpvPlayback,
    backend_note,
    find_subtitles,
    is_playable,
    resolve_backend,
    sibling_media,
)
from nookfm.previews.mpv_backend import MpvCapabilities
from nookfm.settings.pages.feature_pages import build_media_page
from nookfm.ui.media_player import SideViewMediaPlayer

CAPS_MPV = MpvCapabilities(python_mpv=False, libmpv_path=None, mpv_binary="/usr/bin/mpv")
CAPS_NONE = MpvCapabilities(python_mpv=False, libmpv_path=None, mpv_binary=None)


class FakeClient:
    """Records the commands the engine would send to mpv."""

    def __init__(self) -> None:
        self.started = None
        self.loaded = None
        self.commands = []
        self.paused = None
        self.volume = None
        self.muted = None
        self.speed = None
        self.seeks = []
        self.stopped = False
        self.released = False

    def ensure_started(self, is_video: bool) -> bool:
        self.started = is_video
        return True

    def load_file(self, path: Path, is_video: bool, start_paused: bool = True) -> bool:
        self.loaded = (Path(path), is_video, start_paused)
        return True

    def set_paused(self, paused: bool) -> None:
        self.paused = paused

    def seek_seconds(self, pos_s: float) -> None:
        self.seeks.append(pos_s)

    def set_volume(self, value: int) -> None:
        self.volume = value

    def set_muted(self, muted: bool) -> None:
        self.muted = muted

    def set_speed(self, speed: float) -> None:
        self.speed = speed

    def command(self, *args):
        self.commands.append(args)
        return True

    def stop(self) -> None:
        self.stopped = True

    def release(self) -> None:
        self.released = True


class TestSubtitles(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-subs-"))
        self.movie = self.dir / "movie.mkv"
        self.movie.write_bytes(b"\x00")

    def test_same_name_and_language_tag(self) -> None:
        (self.dir / "movie.srt").write_text("1\n")
        (self.dir / "movie.en.vtt").write_text("WEBVTT\n")
        (self.dir / "other.srt").write_text("1\n")
        found = [p.name for p in find_subtitles(self.movie)]
        self.assertEqual(found, ["movie.en.vtt", "movie.srt"])

    def test_subs_folder(self) -> None:
        subdir = self.dir / "subs"
        subdir.mkdir()
        (subdir / "movie.eng.srt").write_text("1\n")
        self.assertEqual([p.name for p in find_subtitles(self.movie)], ["movie.eng.srt"])

    def test_no_subtitles_is_empty(self) -> None:
        self.assertEqual(find_subtitles(self.movie), [])


class TestSiblings(unittest.TestCase):
    def test_natural_order_and_playable_only(self) -> None:
        d = Path(tempfile.mkdtemp(prefix="nookfm-sib-"))
        for name in ("track10.mp3", "track2.mp3", "notes.txt", "clip.mp4"):
            (d / name).write_bytes(b"\x00")
        names = [p.name for p in sibling_media(d / "track2.mp3")]
        self.assertEqual(names, ["clip.mp4", "track2.mp3", "track10.mp3"])
        self.assertTrue(is_playable(d / "clip.mp4"))
        self.assertFalse(is_playable(d / "notes.txt"))

    def test_self_included_when_missing(self) -> None:
        d = Path(tempfile.mkdtemp(prefix="nookfm-sib2-"))
        lonely = d / "lonely.flac"
        lonely.write_bytes(b"\x00")
        self.assertEqual(sibling_media(lonely), [lonely])


class TestBackendChoice(unittest.TestCase):
    def test_auto_prefers_mpv(self) -> None:
        self.assertEqual(resolve_backend("auto", CAPS_MPV), "mpv")
        self.assertEqual(resolve_backend("auto", CAPS_NONE), "qt")

    def test_explicit_choices(self) -> None:
        self.assertEqual(resolve_backend("qt", CAPS_MPV), "qt")
        self.assertEqual(resolve_backend("external", CAPS_MPV), "external")
        self.assertEqual(resolve_backend("mpv", CAPS_NONE), "qt")

    def test_note_explains_fallback(self) -> None:
        self.assertIn("libmpv", backend_note("auto", MpvCapabilities(True, None, "/usr/bin/mpv")))
        self.assertIn("not installed", backend_note("mpv", CAPS_NONE))
        self.assertIn("QtMultimedia", backend_note("qt", CAPS_MPV))


class TestMpvEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-mpv-"))
        self.file = self.dir / "clip.mp4"
        self.file.write_bytes(b"\x00")
        self.sub = self.dir / "clip.srt"
        self.sub.write_text("1\n")
        self.engine = MpvPlayback(caps=CAPS_MPV)
        self.client = FakeClient()
        self.engine._client = self.client
        self.engine._kind = "mpv"

    def test_load_sends_every_setting(self) -> None:
        ok = self.engine.load(
            self.file, is_video=True, start_paused=True,
            subtitles=[self.sub], loop=True, volume=55, muted=True, speed=1.5,
        )
        self.assertTrue(ok)
        self.assertEqual(self.client.loaded[0], self.file)
        self.assertTrue(self.client.loaded[1])
        self.assertEqual(self.client.volume, 55)
        self.assertTrue(self.client.muted)
        self.assertEqual(self.client.speed, 1.5)
        self.assertIn(("set_property", "loop-file", "inf"), self.client.commands)
        self.assertIn(("sub-add", str(self.sub), "select"), self.client.commands)
        self.assertTrue(self.engine.is_loaded(self.file))
        self.assertEqual(self.engine.kind, "mpv")

    def test_toggle_paused_round_trip(self) -> None:
        self.engine.load(self.file, is_video=False, start_paused=True)
        self.assertFalse(self.engine.playing)
        self.assertTrue(self.engine.toggle_paused())
        self.assertFalse(self.client.paused)
        self.assertFalse(self.engine.toggle_paused())
        self.assertTrue(self.client.paused)

    def test_seek_volume_speed_and_release(self) -> None:
        self.engine.load(self.file, is_video=False)
        self.engine.seek(12.5)
        self.engine.set_volume(20)
        self.engine.set_speed(2.0)
        self.engine.set_muted(True)
        self.engine.clear_subtitles()
        self.assertIn(12.5, self.client.seeks)
        self.assertEqual(self.client.volume, 20)
        self.assertEqual(self.client.speed, 2.0)
        self.assertIn(("set_property", "sid", "no"), self.client.commands)
        self.engine.release()
        self.assertTrue(self.client.released)
        self.assertIsNone(self.engine.loaded_path)

    def test_no_mpv_available(self) -> None:
        engine = MpvPlayback(caps=CAPS_NONE)
        self.assertFalse(engine.available)
        self.assertFalse(engine.load(self.file, is_video=False))


class TestPlayerWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-player-"))
        self.first = self.dir / "a.mp3"
        self.second = self.dir / "b.mp3"
        for f in (self.first, self.second):
            f.write_bytes(b"\x00")
        (self.dir / "a.srt").write_text("1\n")
        self.player = SideViewMediaPlayer(compact=True)

    def tearDown(self) -> None:
        self.player.stop_and_release(release_audio=True)
        self.player.deleteLater()

    def test_load_collects_siblings_and_subtitles(self) -> None:
        self.player.load_media(self.first, is_video=False)
        self.assertEqual(len(self.player._siblings), 2)
        self.assertTrue(self.player._btn_prev.isEnabled())
        self.assertTrue(self.player._btn_next.isEnabled())
        self.assertEqual([p.name for p in self.player._subtitles], ["a.srt"])
        self.assertEqual(self.player._btn_subs.text(), "CC 1")

    def test_siblings_off_disables_buttons(self) -> None:
        self.player.apply_prefs(play_siblings=False)
        self.player.load_media(self.first, is_video=False)
        self.assertFalse(self.player._btn_prev.isEnabled())
        self.assertFalse(self.player._btn_next.isEnabled())

    def test_next_steps_through_the_folder(self) -> None:
        self.player.load_media(self.first, is_video=False)
        self.player.play_sibling(1)
        self.assertEqual(self.player._current_path, self.second)
        self.player.play_sibling(1)
        self.assertEqual(self.player._current_path, self.first)

    def test_subtitle_cycle_needs_mpv(self) -> None:
        self.player.load_media(self.first, is_video=False)
        self.player.cycle_subtitles()
        self.assertIn("mpv", self.player._status_lbl.text())

    def test_no_subtitles_message(self) -> None:
        self.player.load_media(self.second, is_video=False)
        self.assertFalse(self.player._btn_subs.isEnabled())
        self.player.cycle_subtitles()
        self.assertIn("No subtitles", self.player._status_lbl.text())


class TestMediaSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp(prefix="nookfm-mediasettings-"))
        cls.core = NookCoreApp(base_dir_override=cls.tmp / "state", load_plugins=False)

    def test_new_defaults_exist(self) -> None:
        media = default_config()["media"]
        for key in ("prefer_mpv", "subtitles_auto", "play_siblings", "default_speed"):
            self.assertIn(key, media)

    def test_backend_combo_offers_mpv(self) -> None:
        page = build_media_page(self.core, None)
        combos = page.findChildren(QComboBox)
        data = []
        for combo in combos:
            data.extend(combo.itemData(i) for i in range(combo.count()))
        self.assertIn("mpv", data)
        self.assertIn("qt", data)

    def test_toggles_write_settings(self) -> None:
        page = build_media_page(self.core, None)
        before = self.core.config.get("media.subtitles_auto", True)
        target = None
        for box in page.findChildren(QCheckBox):
            if "subtitle" in box.text().lower():
                target = box
                break
        self.assertIsNotNone(target)
        target.setChecked(not before)
        self.assertEqual(self.core.config.get("media.subtitles_auto"), not before)

    def test_speed_spin_writes_setting(self) -> None:
        page = build_media_page(self.core, None)
        spins = page.findChildren(QDoubleSpinBox)
        self.assertTrue(spins)
        spins[0].setValue(1.25)
        self.assertAlmostEqual(float(self.core.config.get("media.default_speed")), 1.25, places=2)


if __name__ == "__main__":
    unittest.main()
