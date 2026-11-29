"""The preview picture comes from an ffmpeg pipe: args, real frames, fallback, settings."""

from __future__ import annotations

import os
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.config import default_config
from nookfm.previews import frame_stream
from nookfm.previews.frame_stream import FrameStream, build_args, ffmpeg_available

CLIP = Path("/tmp/show2/t.mp4")


class FrameStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_defaults(self):
        m = default_config()["media"]
        self.assertEqual(m["preview_video_engine"], "ffmpeg")
        self.assertEqual(m["preview_fps"], 20)
        self.assertEqual(m["preview_width"], 640)
        self.assertTrue(m["preview_hwdecode"])

    def test_build_args(self):
        a = build_args(Path("/x/a.mp4"), 3.5, 640, 20, True)
        self.assertIn("-hwaccel", a)
        self.assertIn("rawvideo", a)
        self.assertTrue(any("fps=20" in x and "scale=640" in x for x in a))
        self.assertNotIn("-hwaccel", build_args(Path("/x/a.mp4"), 0, 640, 20, False))

    @unittest.skipUnless(ffmpeg_available() and CLIP.exists(), "needs ffmpeg and the sample clip")
    def test_frames_arrive(self):
        got = []
        s = FrameStream()
        s.frame_ready.connect(got.append)
        self.assertTrue(s.start(CLIP, 0.0, width=320, fps=10, hwdecode=False))
        end = time.time() + 6
        while not got and time.time() < end:
            QApplication.processEvents()
            time.sleep(0.02)
        s.stop()
        self.assertTrue(got)
        self.assertLessEqual(got[0].width(), 320)

    def test_missing_ffmpeg(self):
        with mock.patch.object(frame_stream.shutil, "which", return_value=None):
            self.assertFalse(frame_stream.ffmpeg_available())


if __name__ == "__main__":
    unittest.main()
