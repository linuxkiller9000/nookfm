"""Persistent music bar: queue order, repeat and shuffle, labels, and the wiring."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.music_bar import MusicBar, PlayQueue, format_clock


class QueueCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tracks = [Path(f"/music/{n}.mp3") for n in ("a", "b", "c")]

    def test_forward_and_back_with_no_repeat(self) -> None:
        q = PlayQueue(self.tracks)
        self.assertEqual(q.current().name, "a.mp3")
        self.assertEqual(q.next_track().name, "b.mp3")
        self.assertEqual(q.next_track().name, "c.mp3")
        self.assertIsNone(q.next_track())
        self.assertEqual(q.previous_track().name, "b.mp3")

    def test_repeat_all_wraps(self) -> None:
        q = PlayQueue(self.tracks, repeat="all")
        q.index = 2
        self.assertEqual(q.next_track().name, "a.mp3")
        self.assertEqual(q.previous_track().name, "c.mp3")

    def test_repeat_one_keeps_the_track(self) -> None:
        q = PlayQueue(self.tracks, repeat="one")
        q.index = 1
        self.assertEqual(q.next_track().name, "b.mp3")
        self.assertEqual(q.on_finished().name, "b.mp3")

    def test_finished_stops_at_the_end(self) -> None:
        q = PlayQueue(self.tracks)
        q.index = 2
        self.assertIsNone(q.on_finished())

    def test_shuffle_keeps_the_starting_track_and_covers_the_queue(self) -> None:
        q = PlayQueue(self.tracks, shuffle=True)
        self.assertEqual(q.current().name, "a.mp3")
        seen = {q.current().name}
        for _ in range(2):
            nxt = q.next_track()
            self.assertIsNotNone(nxt)
            seen.add(nxt.name)
        self.assertEqual(seen, {"a.mp3", "b.mp3", "c.mp3"})

    def test_shuffle_off_keeps_the_track_and_returns_to_plain_order(self) -> None:
        q = PlayQueue(self.tracks, shuffle=True)
        q.next_track()
        playing = q.current()
        q.set_shuffle(False)
        self.assertEqual(q.current(), playing)
        position = q.tracks.index(playing)
        expected = q.tracks[position + 1] if position + 1 < len(q.tracks) else None
        self.assertEqual(q.next_track(), expected)

    def test_empty_queue(self) -> None:
        q = PlayQueue([])
        self.assertIsNone(q.current())
        self.assertIsNone(q.next_track())
        self.assertIsNone(q.on_finished())

    def test_clock_format(self) -> None:
        self.assertEqual(format_clock(0), "0:00")
        self.assertEqual(format_clock(65_000), "1:05")
        self.assertEqual(format_clock(-5), "0:00")


class MusicBarCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-bar-"))
        self.music = self.base / "music"
        self.music.mkdir(parents=True)
        self.files = []
        for name in ("one.mp3", "two.mp3"):
            path = self.music / name
            path.write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x00")
            self.files.append(path)
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.bar = MusicBar(self.core)

    def test_starts_hidden_and_empty(self) -> None:
        self.assertIsNone(self.bar.current_path())
        self.assertEqual(self.bar.title_lbl.text(), "Nothing playing")

    def test_play_paths_sets_the_queue_and_labels(self) -> None:
        self.bar.play_paths(self.files, 1)
        self.assertEqual(self.bar.current_path(), self.files[1])
        self.assertEqual(self.bar.queue_paths(), self.files)
        self.assertIn("two", self.bar.title_lbl.text())
        self.assertTrue(self.bar.isVisible())

    def test_next_and_previous_move_through_the_queue(self) -> None:
        self.bar.play_paths(self.files, 0)
        self.bar.next()
        self.assertEqual(self.bar.current_path(), self.files[1])
        self.bar.previous()
        self.assertEqual(self.bar.current_path(), self.files[0])

    def test_remembered_queue_is_written_and_restored(self) -> None:
        self.bar.play_paths(self.files, 1)
        self.assertEqual(self.core.config.get("player.last_track"), str(self.files[1]))
        other = MusicBar(self.core)
        self.assertTrue(other.restore_last(autoplay=False))
        self.assertEqual(other.current_path(), self.files[1])

    def test_remember_off_leaves_no_state(self) -> None:
        self.core.config.set("player.remember_queue", False)
        self.bar.play_paths(self.files, 0)
        self.assertEqual(self.core.config.get("player.last_queue", []), [])

    def test_repeat_cycles_and_is_saved(self) -> None:
        self.assertEqual(self.core.config.get("player.repeat", "off"), "off")
        self.bar._cycle_repeat()
        self.assertEqual(self.core.config.get("player.repeat"), "all")
        self.bar._cycle_repeat()
        self.assertEqual(self.core.config.get("player.repeat"), "one")
        self.bar._cycle_repeat()
        self.assertEqual(self.core.config.get("player.repeat"), "off")

    def test_shuffle_toggle_is_saved(self) -> None:
        self.bar.shuffle_btn.setChecked(True)
        self.assertTrue(self.core.config.get("player.shuffle"))
        self.bar.shuffle_btn.setChecked(False)
        self.assertFalse(self.core.config.get("player.shuffle"))

    def test_volume_slider_writes_the_shared_setting(self) -> None:
        self.bar.volume.setValue(42)
        self.assertEqual(self.core.config.get("media.volume"), 42)

    def test_hide_bar_emits_closed(self) -> None:
        seen = []
        self.bar.closed.connect(lambda: seen.append(True))
        self.bar.hide_bar()
        self.assertEqual(seen, [True])


class MusicBarWindowCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nookfm-barwin-"))
        self.music = self.base / "music"
        self.music.mkdir(parents=True)
        for name in ("one.mp3", "two.mp3"):
            (self.music / name).write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x00")
        (self.music / "notes.txt").write_text("x", encoding="utf-8")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        from nookfm.ui.main_window import MainWindow

        self.win = MainWindow(self.core, start_path=self.music)

    def test_window_builds_the_bar_on_first_use(self) -> None:
        """The music bar is lazy: startup keeps only its slot."""
        self.assertIsNone(self.win.music_bar)
        bar = self.win._ensure_music_bar()
        self.assertIsNotNone(bar)
        self.assertFalse(bar.isVisible())

    def test_audio_goes_to_the_bar_and_text_does_not(self) -> None:
        self.assertTrue(self.win._should_play_in_bar(self.music / "one.mp3"))
        self.assertFalse(self.win._should_play_in_bar(self.music / "notes.txt"))

    def test_playing_queues_only_audio_from_the_folder(self) -> None:
        self.win.play_in_music_bar([self.music / "one.mp3"])
        names = [p.name for p in self.win.music_bar.queue_paths()]
        self.assertEqual(names, ["one.mp3", "two.mp3"])

    def test_bar_switched_off_keeps_audio_out_of_it(self) -> None:
        self.core.config.set("player.music_bar", False)
        self.assertFalse(self.win._should_play_in_bar(self.music / "one.mp3"))


if __name__ == "__main__":
    unittest.main()
