"""Tests for ffc conversions (real ffmpeg/ImageMagick/archives), side-view previews, and plugins."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from nookfm.conversion.registry import ConversionOptions
from nookfm.core.application import NookCoreApp


class TestConversionPreviewsPlugins(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nookfm_test_cpp_")
        self.root = Path(self._tmp.name)
        self.core = NookCoreApp(base_dir_override=self.root / "app", load_plugins=False)
        self.files = self.root / "files"
        self.files.mkdir()

    def tearDown(self) -> None:
        self.core.shutdown()
        self._tmp.cleanup()

    def test_ffc_archive_repack(self) -> None:
        sample = self.files / "hello.txt"
        sample.write_text("hello ffc", encoding="utf-8")
        res_zip = self.core.conversions.convert_sync(sample, ConversionOptions(output_format="zip"))
        self.assertTrue(res_zip.outputs[0].is_file())
        self.assertTrue(sample.is_file())

        res_tgz = self.core.conversions.convert_sync(res_zip.outputs[0], ConversionOptions(output_format="tar.gz"))
        self.assertTrue(res_tgz.outputs[0].name.endswith(".tar.gz"))
        self.assertTrue(res_tgz.outputs[0].is_file())

    def test_ffc_image_conversion_if_available(self) -> None:
        convert_exe = shutil.which("magick") or shutil.which("convert")
        if not convert_exe:
            self.skipTest("ImageMagick not installed")
        src_png = self.files / "sample.png"
        subprocess.run([convert_exe, "-size", "32x32", "xc:skyblue", str(src_png)], check=True)
        res = self.core.conversions.convert_sync(src_png, ConversionOptions(output_format="jpg", custom_quality=80))
        self.assertTrue(res.outputs[0].is_file())
        self.assertGreater(res.outputs[0].stat().st_size, 0)
        self.assertTrue(src_png.is_file())

        # Also test side-view image inspection & thumbnail cache
        entry = self.core.browser.stat_entry(src_png)
        assert entry is not None
        prev = self.core.previews.build_preview(entry, generate_thumb=True)
        self.assertEqual(prev.metadata.get("Dimensions"), "32 × 32")

    def test_ffc_audio_and_video_conversion_if_ffmpeg_available(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg not installed")
        # Generate a 1-second synthetic WAV and MP4 using ffmpeg lavfi
        src_wav = self.files / "tone.wav"
        subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5", str(src_wav)],
            capture_output=True,
            check=True,
        )
        res_audio = self.core.conversions.convert_sync(src_wav, ConversionOptions(output_format="mp3", audio_bitrate="128k"))
        self.assertTrue(res_audio.outputs[0].is_file())
        self.assertGreater(res_audio.outputs[0].stat().st_size, 0)

        src_mp4 = self.files / "clip.mp4"
        subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=0.5", "-pix_fmt", "yuv420p", str(src_mp4)],
            capture_output=True,
            check=True,
        )
        res_gif = self.core.conversions.convert_sync(src_mp4, ConversionOptions(output_format="gif", gif_fps=6, gif_width=64))
        self.assertTrue(res_gif.outputs[0].is_file())

        # Also verify side-view video metadata & thumbnail extraction
        entry = self.core.browser.stat_entry(src_mp4)
        assert entry is not None
        prev = self.core.previews.build_preview(entry, generate_thumb=True)
        self.assertEqual(prev.kind, "video")
        self.assertIsNotNone(prev.thumbnail_path)

    def test_side_view_bounded_text_preview(self) -> None:
        big_txt = self.files / "large.log"
        big_txt.write_text("A" * 100_000, encoding="utf-8")
        entry = self.core.browser.stat_entry(big_txt)
        assert entry is not None
        prev = self.core.previews.build_preview(entry, generate_thumb=False)
        self.assertTrue(prev.text_truncated)
        self.assertEqual(len(prev.text_preview), 64 * 1024)

    def test_plugin_loading_and_error_isolation(self) -> None:
        example_dir = Path(__file__).resolve().parent.parent / "examples" / "plugins" / "word_count_plugin"
        loaded = self.core.plugins.install_from_directory(example_dir)
        self.assertTrue(loaded.loaded)
        self.assertEqual(loaded.error, "")
        self.assertTrue(any(a.action_id == "word_count.count" for a in self.core.plugins.context_actions("file")))

        txt = self.files / "poem.txt"
        txt.write_text("one two\nthree\n", encoding="utf-8")
        entry = self.core.browser.stat_entry(txt)
        assert entry is not None
        meta = self.core.plugins.collect_metadata(entry)
        self.assertEqual(meta.get("Lines"), "2")
        self.assertEqual(meta.get("Words"), "3")

        # Broken plugin must be isolated without crashing NookCoreApp
        broken_dir = self.core.plugins.plugins_dir / "broken_plugin"
        broken_dir.mkdir(parents=True)
        (broken_dir / "plugin.json").write_text('{"id": "broken", "name": "Broken", "version": "1.0", "entry_point": "plugin.py:Broken"}')
        (broken_dir / "plugin.py").write_text("class Broken:\n    def activate(self, ctx):\n        raise RuntimeError('boom')\n")

        plugins = self.core.plugins.discover_and_load()
        broken = next(p for p in plugins if p.manifest.plugin_id == "broken")
        self.assertFalse(broken.loaded)
        self.assertIn("boom", broken.error)


if __name__ == "__main__":
    unittest.main()
