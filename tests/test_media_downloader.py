"""Media downloader: command building, output parsing, fake yt-dlp run, missing tools, dialog."""

from __future__ import annotations

import os
import stat
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.media import downloader as dl

FAKE = """#!/bin/sh
echo "__NOOK_TITLE__Fake Song"
echo "[download]  10.0% of 3MiB"
echo "[download]  55.5% of 3MiB"
echo "[download] 100% of 3MiB"
for a in "$@"; do last="$a"; done
dir="."
prev=""
for a in "$@"; do if [ "$prev" = "-P" ]; then dir="$a"; fi; prev="$a"; done
echo data > "$dir/fake_song.out"
exit 0
"""


def tools(yt=("yt-dlp",), ffmpeg=True, spotdl=None):
    return dl.ToolStatus(yt_dlp=list(yt) if yt else None, ffmpeg=ffmpeg, spotdl=spotdl)


class Build(unittest.TestCase):
    def test_audio_command(self):
        cmd, err = dl.build_command(dl.DownloadRequest("https://x.org/v", "/tmp/o", "audio", "mp3", "192"), tools())
        self.assertEqual(err, "")
        self.assertIn("-x", cmd)
        self.assertEqual(cmd[cmd.index("--audio-quality") + 1], "192K")
        self.assertEqual(cmd[cmd.index("-P") + 1], "/tmp/o")

    def test_video_command(self):
        cmd, _ = dl.build_command(dl.DownloadRequest("https://x.org/v", "/tmp/o", "video", video_format="mkv", video_quality="720"), tools())
        self.assertIn("bv*[height<=720]+ba/b[height<=720]/b", cmd)
        self.assertEqual(cmd[cmd.index("--merge-output-format") + 1], "mkv")
        cmd, _ = dl.build_command(dl.DownloadRequest("https://x.org/v", "/tmp/o", "video", video_quality="best"), tools())
        self.assertIn("bv*+ba/b", cmd)

    def test_clear_errors(self):
        _c, e = dl.build_command(dl.DownloadRequest("https://x.org", "/t"), tools(yt=None))
        self.assertIn("yt-dlp is not installed", e)
        _c, e = dl.build_command(dl.DownloadRequest("https://x.org", "/t"), tools(ffmpeg=False))
        self.assertIn("ffmpeg is not installed", e)
        _c, e = dl.build_command(dl.DownloadRequest("https://open.spotify.com/track/1", "/t"), tools())
        self.assertIn("spotdl", e)
        _c, e = dl.build_command(dl.DownloadRequest("ftp://x", "/t"), tools())
        self.assertIn("http", e)

    def test_spotify_uses_spotdl(self):
        cmd, e = dl.build_command(dl.DownloadRequest("https://open.spotify.com/track/1", "/t", audio_quality="best"), tools(spotdl=["spotdl"]))
        self.assertEqual(e, "")
        self.assertEqual(cmd[0], "spotdl")
        self.assertEqual(cmd[cmd.index("--bitrate") + 1], "auto")

    def test_parsing(self):
        self.assertEqual(dl.parse_progress("[download]  42.4% of 3MiB"), 42)
        self.assertIsNone(dl.parse_progress("something 50%"))
        self.assertEqual(dl.parse_title("__NOOK_TITLE__Hello"), "Hello")
        self.assertEqual(dl.extract_urls("see https://a.com/x, and (https://b.org/y)"), ["https://a.com/x", "https://b.org/y"])


class Run(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_fake_download_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "yt-dlp"
            script.write_text(FAKE)
            script.chmod(script.stat().st_mode | stat.S_IEXEC)
            out = Path(d) / "out"
            w = dl.DownloadWorker(dl.DownloadRequest("https://x.org/v", str(out)), tools(yt=(str(script),)))
            seen = {"title": "", "pct": [], "done": None}
            w.title.connect(lambda t: seen.__setitem__("title", t))
            w.progress.connect(seen["pct"].append)
            w.finished_ok.connect(lambda ok, m: seen.__setitem__("done", (ok, m)))
            w.start()
            end = time.time() + 15
            while seen["done"] is None and time.time() < end:
                self.app.processEvents()
                time.sleep(0.02)
            w.wait(5000)
            self.app.processEvents()
            self.assertTrue(seen["done"][0], seen)
            self.assertEqual(seen["title"], "Fake Song")
            self.assertIn(56, seen["pct"])
            self.assertTrue((out / "fake_song.out").exists())

    def test_missing_tool_reports_without_crash(self):
        w = dl.DownloadWorker(dl.DownloadRequest("https://x.org/v", "/tmp/x"), tools(yt=None))
        got = []
        w.finished_ok.connect(lambda ok, m: got.append((ok, m)))
        w.run()  # synchronous: no thread needed to check the message
        self.assertFalse(got[0][0])
        self.assertIn("yt-dlp", got[0][1])

    def test_dialog_options_follow_mode(self):
        from nookfm.ui.dialogs.media_download import MediaDownloadDialog

        class Cfg(dict):
            def get(self, k, d=None):
                return dict.get(self, k, d)

            def set(self, k, v, save=True):
                self[k] = v

        dlg = MediaDownloadDialog(None, Cfg(), "https://x.org/v")
        self.assertEqual(dlg.url_edit.text(), "https://x.org/v")
        self.assertEqual(dlg.fmt.currentText(), "mp3")
        dlg.mode.setCurrentIndex(dlg.mode.findData("video"))
        self.assertIn("mp4", [dlg.fmt.itemText(i) for i in range(dlg.fmt.count())])
        self.assertEqual(dlg.request().mode, "video")


if __name__ == "__main__":
    unittest.main()


class Quick(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_sidebar_downloader_runs_with_fake_tools(self):
        from nookfm.ui.quick_download import QuickDownload

        class Cfg(dict):
            def get(self, k, d=None):
                return dict.get(self, k, d)

            def set(self, k, v, save=True):
                self[k] = v

        with tempfile.TemporaryDirectory() as d:
            bindir = Path(d) / "bin"
            bindir.mkdir()
            for name, body in (("yt-dlp", FAKE), ("ffmpeg", "#!/bin/sh\nexit 0\n")):
                f = bindir / name
                f.write_text(body)
                f.chmod(f.stat().st_mode | stat.S_IEXEC)
            old = os.environ["PATH"]
            os.environ["PATH"] = str(bindir) + os.pathsep + old
            try:
                cfg = Cfg({"browser.download_folder": str(Path(d) / "out")})
                w = QuickDownload(cfg)
                w.link.setText("https://x.org/watch?v=1")
                w.start()
                end = time.time() + 15
                while w.busy() and time.time() < end:
                    self.app.processEvents()
                    time.sleep(0.02)
                for _ in range(20):
                    self.app.processEvents()
                    time.sleep(0.02)
                self.assertTrue(w.status.text().startswith("Done"), w.status.text())
                self.assertTrue((Path(d) / "out" / "fake_song.out").exists())
            finally:
                os.environ["PATH"] = old

    def test_bad_link_message(self):
        from nookfm.ui.quick_download import QuickDownload

        w = QuickDownload({"get": None} and type("C", (dict,), {"get": lambda s, k, d=None: d, "set": lambda s, k, v, save=True: None})())
        w.link.setText("not a link")
        w.start()
        self.assertIn("http", w.status.text())
