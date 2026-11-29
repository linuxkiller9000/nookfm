"""Media view: justified rows, video cards, selection, settings."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui.main_window import MainWindow
from nookfm.ui.media_gallery import format_clock


def pump(app, seconds: float = 0.6) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class MediaGalleryCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from PIL import Image

        self.base = Path(tempfile.mkdtemp(prefix="nookfm-media-"))
        self.work = self.base / "pics"
        self.work.mkdir()
        for i, (w, h) in enumerate([(800, 600), (600, 900), (1200, 600), (500, 500), (900, 600), (700, 700)]):
            Image.new("RGB", (w, h), (30 * i, 90, 160)).save(self.work / f"p{i}.png")
        (self.work / "sub").mkdir()
        (self.work / "a.txt").write_text("x")
        (self.work / "clip.mp4").write_bytes(b"not a real video")
        self.core = NookCoreApp(base_dir_override=self.base / "state", load_plugins=False)
        self.win = MainWindow(self.core, start_path=self.work)
        self.win.resize(1200, 760)
        self.win.show()
        pump(self.app)
        self.win.set_view_mode("media")
        pump(self.app)
        self.mv = self.win.file_area()._media_view
        self.addCleanup(self.win.close)

    def test_format_clock(self) -> None:
        self.assertEqual(format_clock(49), "0:49")
        self.assertEqual(format_clock(3725), "1:02:05")

    def test_rows_fill_the_width_and_never_overlap(self) -> None:
        photos = [t for t in self.mv._tiles if t.kind == "photo"]
        self.assertEqual(len(photos), 6)
        for a in photos:
            for b in photos:
                if a is not b:
                    self.assertFalse(a.rect.intersects(b.rect))
        rows: dict[int, list] = {}
        for t in photos:
            rows.setdefault(t.rect.top(), []).append(t)
        full = max(rows.values(), key=lambda r: max(x.rect.right() for x in r))
        right = max(x.rect.right() for x in full)
        self.assertGreaterEqual(right, self.mv.viewport().width() - 14)

    def test_aspect_ratio_follows_the_picture(self) -> None:
        by_name = {self.mv._entries[t.row].name: t for t in self.mv._tiles if t.kind == "photo"}
        tall = by_name["p1.png"].rect
        self.assertGreater(tall.height(), tall.width())

    def test_sections_and_selection(self) -> None:
        kinds = {t.kind for t in self.mv._tiles}
        self.assertEqual(kinds, {"folder", "photo", "video", "other"})
        first = self.mv._tiles[0]
        self.mv._selected = {first.row}
        self.assertEqual(len(self.win.file_area().selected_entries()), 1)

    def test_setting_changes_row_height(self) -> None:
        before = max(t.rect.height() for t in self.mv._tiles if t.kind == "photo")
        self.core.config.set("files.media_row_height", 90, save=False)
        self.mv.apply_settings()
        after = max(t.rect.height() for t in self.mv._tiles if t.kind == "photo")
        self.assertLess(after, before)

    def test_quick_filter_narrows_media_view(self) -> None:
        area = self.win.file_area()
        area.toggle_filter_bar(True)
        area._filter_edit.setText("p1")
        pump(self.app)
        self.assertEqual(len(self.mv._tiles), 1)

    def test_portrait_video_uses_a_wide_card_by_default(self) -> None:
        videos = [t for t in self.mv._tiles if t.kind == "video"]
        self.assertEqual(len(videos), 1)
        self.assertAlmostEqual(self.mv._aspect(self.mv._entries[videos[0].row]), 16 / 9, places=2)

    def test_hover_preview_can_be_switched_off(self) -> None:
        self.core.config.set("files.media_video_hover_preview", False, save=False)
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        t = next(x for x in self.mv._tiles if x.kind == "video")
        ev = QMouseEvent(QMouseEvent.Type.MouseMove, QPointF(t.rect.center()), Qt.MouseButton.NoButton,
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        self.mv.mouseMoveEvent(ev)
        self.assertFalse(self.mv._hover_timer.isActive())

    def test_view_mode_is_remembered_per_folder(self) -> None:
        self.core.config.set("files.per_folder", {}, save=False)
        self.win.set_view_mode("media")
        pump(self.app)
        self.assertEqual(((self.core.config.get("files.per_folder", {}) or {}).get(str(self.work)) or {}).get("view"), "media")
        other = self.base / "other"
        other.mkdir()
        (other / "x.txt").write_text("x")
        self.win.navigate_to(other)
        pump(self.app)
        # A folder with no memory keeps the mode it was opened with.
        self.win.set_view_mode("grid")
        pump(self.app)
        self.win.navigate_to(self.work)
        pump(self.app)
        self.assertEqual(self.win.file_area()._view_mode, "media")
        self.win.navigate_to(other)
        pump(self.app)
        self.assertEqual(self.win.file_area()._view_mode, "grid")


if __name__ == "__main__":
    unittest.main()
