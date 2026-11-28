"""Unit tests for Overview customizable shortcuts and hardware-accelerated ffmpeg thumbnails."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nookfm.core.application import NookCoreApp
from nookfm.previews.thumbnails import build_ffmpeg_thumbnail_cmd, detect_ffmpeg_hwaccel


class TestOverviewShortcutsAndThumbnails(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / "appbase"
        self.app = NookCoreApp(base_dir_override=self.base, load_plugins=False)

    def tearDown(self) -> None:
        self.app.shutdown()
        self.tmp.cleanup()

    def test_overview_shortcuts_persistence(self) -> None:
        items = [
            {
                "id": "ov_ren1",
                "kind": "builtin",
                "label": "Rename",
                "action": "rename",
                "command": "",
                "run_in_terminal": False,
            },
            {
                "id": "ov_cmd1",
                "kind": "command",
                "label": "Line Count",
                "action": "command",
                "command": "wc -l {file}",
                "run_in_terminal": True,
            },
        ]
        self.app.config.set("sidebars.overview_shortcuts", items)

        reloaded = NookCoreApp(base_dir_override=self.base, load_plugins=False)
        try:
            saved = reloaded.config.get("sidebars.overview_shortcuts", [])
            self.assertEqual(len(saved), 2)
            self.assertEqual(saved[0]["action"], "rename")
            self.assertEqual(saved[1]["command"], "wc -l {file}")
            self.assertTrue(saved[1]["run_in_terminal"])
            self.assertIsNone(reloaded.config.get("ai"))
        finally:
            reloaded.shutdown()

    def test_ffmpeg_hwaccel_thumbnail_command_pipeline(self) -> None:
        caps = detect_ffmpeg_hwaccel(refresh=True)
        self.assertIsInstance(caps.available_hwaccels, tuple)
        self.assertTrue(caps.preferred_hwaccel)

        src = Path("/tmp/sample_clip.mp4")
        dst = Path("/tmp/thumb_out.png")
        cmd = build_ffmpeg_thumbnail_cmd(
            "ffmpeg",
            src,
            dst,
            260,
            seek_sec=3.5,
            hwaccel="qsv",
            fast_keyframe=True,
        )
        # Ensure -hwaccel, -ss before -i, -skip_frame nokey, single frame, and zero audio decoding
        self.assertIn("-hwaccel", cmd)
        self.assertEqual(cmd[cmd.index("-hwaccel") + 1], "qsv")
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertIn("-skip_frame", cmd)
        self.assertIn("nokey", cmd)
        self.assertIn("-an", cmd)
        self.assertIn("-frames:v", cmd)
        self.assertEqual(cmd[cmd.index("-frames:v") + 1], "1")


if __name__ == "__main__":
    unittest.main()
