"""Media view: justified photo rows, YouTube-style video cards, folder chips.

Painted by hand so row layout can follow each picture's real aspect ratio.
Thumbnails come from the shared thumbnail cache and are built off the UI thread.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QToolTip

from nookfm.filesystem.browser import FileEntry
from nookfm.ui.qt_safety import is_qt_valid, safe_emit

THUMB_PX = 360
SECTION_FOLDERS = "Folders"
SECTION_PHOTOS = "Photos"
SECTION_VIDEOS = "Videos"
SECTION_OTHER = "Other files"


def format_clock(seconds: float) -> str:
    total = int(round(max(0.0, seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def probe_duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=8, check=False,
        ).stdout.strip()
        return float(out) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


@dataclass
class _Tile:
    row: int  # index into the entry list
    rect: QRect  # picture rectangle
    kind: str  # folder | photo | video | other
    title_rect: QRect | None = None


class MediaGalleryView(QAbstractScrollArea):
    selection_changed = Signal()
    entry_activated = Signal(object)
    context_requested = Signal(QPoint, list)
    empty_context_requested = Signal(QPoint)
    _thumb_done = Signal(str)
    _hover_done = Signal(str)
    _meta_done = Signal(str)

    def __init__(self, core, parent=None) -> None:
        super().__init__(parent)
        self._core = core
        self._entries: list[FileEntry] = []
        self._tiles: list[_Tile] = []
        self._headers: list[tuple[str, QRect]] = []
        self._selected: set[int] = set()
        self._current = -1
        self._hover = -1
        self._pix: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._missing: set[str] = set()
        self._dims: dict[str, tuple[int, int]] = {}
        self._durations: dict[str, float] = {}
        self._content_h = 0
        self._press_pos = None
        self._hover_key: str = ""
        self._hover_frames: dict[str, QPixmap] = {}
        self._hover_pending: set[str] = set()
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._start_hover_preview)
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._relayout_and_update)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.verticalScrollBar().setSingleStep(40)
        self._thumb_done.connect(self._on_thumb_done)
        self._hover_done.connect(self._on_hover_done)
        self._meta_done.connect(self._on_meta_done)

    # ---- data -----------------------------------------------------
    def set_entries(self, entries: list[FileEntry]) -> None:
        self._entries = list(entries)
        self._selected.clear()
        self._current = -1
        self._hover = -1
        self._pending.clear()
        self._relayout()
        self.viewport().update()
        self.selection_changed.emit()

    def selected_entries(self) -> list[FileEntry]:
        return [self._entries[i] for i in sorted(self._selected) if 0 <= i < len(self._entries)]

    def select_all(self) -> None:
        self._selected = set(range(len(self._entries)))
        self.viewport().update()
        self.selection_changed.emit()

    # ---- settings -------------------------------------------------
    def _cfg(self, key: str, default):
        return self._core.config.get(f"files.{key}", default)

    def apply_settings(self) -> None:
        self._relayout()
        self.viewport().update()

    # ---- layout ---------------------------------------------------
    def _aspect(self, e: FileEntry) -> float:
        key = str(e.path)
        pm = self._pix.get(key)
        if pm is not None and pm.height() > 0:
            return max(0.4, min(3.5, pm.width() / pm.height()))
        dims = self._dims.get(key)
        if dims is None and e.category == "image":
            size = QImageReader(key).size()
            dims = (size.width(), size.height()) if size.isValid() else (0, 0)
            self._dims[key] = dims
        if dims and dims[0] and dims[1]:
            return max(0.4, min(3.5, dims[0] / dims[1]))
        return 16 / 9 if e.category == "video" else 4 / 3

    def _relayout(self) -> None:
        width = max(200, self.viewport().width())
        pad = 12
        gap = int(self._cfg("media_gap", 6))
        target_h = int(self._cfg("media_row_height", 180))
        avail = width - 2 * pad
        self._tiles = []
        self._headers = []
        fm = QFontMetrics(self.font())
        y = pad
        groups: dict[str, list[int]] = {SECTION_FOLDERS: [], SECTION_PHOTOS: [], SECTION_VIDEOS: [], SECTION_OTHER: []}
        for i, e in enumerate(self._entries):
            if e.is_dir:
                groups[SECTION_FOLDERS].append(i)
            elif e.category == "image":
                groups[SECTION_PHOTOS].append(i)
            elif e.category == "video":
                groups[SECTION_VIDEOS].append(i)
            else:
                groups[SECTION_OTHER].append(i)
        show_heads = bool(self._cfg("media_section_headers", True))
        for name, idxs in groups.items():
            if not idxs:
                continue
            if show_heads:
                self._headers.append((f"{name}  {len(idxs)}", QRect(pad, y, avail, 22)))
                y += 28
            if name in (SECTION_FOLDERS, SECTION_OTHER):
                cw, ch = 200, 40
                per = max(1, (avail + gap) // (cw + gap))
                for n, i in enumerate(idxs):
                    r, c = divmod(n, per)
                    rect = QRect(pad + c * (cw + gap), y + r * (ch + gap), cw, ch)
                    self._tiles.append(_Tile(i, rect, "folder" if name == SECTION_FOLDERS else "other"))
                y += ((len(idxs) + per - 1) // per) * (ch + gap) + 10
            elif name == SECTION_PHOTOS:
                row: list[int] = []
                total = 0.0
                for i in idxs:
                    a = self._aspect(self._entries[i])
                    row.append(i)
                    total += a
                    if total * target_h + gap * (len(row) - 1) >= avail:
                        y = self._place_row(row, y, avail, pad, gap, target_h, justify=True)
                        row, total = [], 0.0
                if row:
                    y = self._place_row(row, y, avail, pad, gap, target_h, justify=False)
                y += 10
            else:
                card_w = int(self._cfg("media_video_card_width", 280))
                per = max(1, (avail + gap) // (card_w + gap))
                cw = (avail - gap * (per - 1)) // per
                ph = int(cw * 9 / 16)
                title_h = fm.height() + 8
                for n, i in enumerate(idxs):
                    r, c = divmod(n, per)
                    x = pad + c * (cw + gap)
                    top = y + r * (ph + title_h + gap + 6)
                    self._tiles.append(_Tile(i, QRect(x, top, cw, ph), "video", QRect(x, top + ph + 4, cw, title_h)))
                y += ((len(idxs) + per - 1) // per) * (ph + title_h + gap + 6) + 10
        self._content_h = y + pad
        vbar = self.verticalScrollBar()
        vbar.setRange(0, max(0, self._content_h - self.viewport().height()))
        vbar.setPageStep(self.viewport().height())

    def _place_row(self, row: list[int], y: int, avail: int, pad: int, gap: int, target_h: int, justify: bool) -> int:
        asp = [self._aspect(self._entries[i]) for i in row]
        if justify:
            h = (avail - gap * (len(row) - 1)) / sum(asp)
        else:
            h = target_h
        h = int(h)
        x = float(pad)
        for n, (i, a) in enumerate(zip(row, asp)):
            w = a * h
            if justify and n == len(row) - 1:
                w = pad + avail - x
            self._tiles.append(_Tile(i, QRect(int(x), y, int(w), h), "photo"))
            x += w + gap
        return y + h + gap

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    # ---- thumbnails ----------------------------------------------
    def _pixmap_for(self, e: FileEntry) -> QPixmap | None:
        key = str(e.path)
        pm = self._pix.get(key)
        if pm is not None:
            return pm
        if key in self._missing or e.category not in ("image", "video"):
            return None
        cached = self._core.thumbnails.get_cached(e.path, THUMB_PX)
        if cached is not None:
            pm = QPixmap(str(cached))
            if not pm.isNull():
                self._pix[key] = pm
                return pm
            self._missing.add(key)
            return None
        if key not in self._pending and len(self._pending) < 6:
            self._pending.add(key)
            self._request_thumb(e)
        return None

    def _request_thumb(self, e: FileEntry) -> None:
        def _run(_ctx):
            return self._core.thumbnails.generate_thumbnail(e.path, e.category, THUMB_PX)

        def _done(_rec, result):
            if is_qt_valid(self):
                safe_emit(self, self._thumb_done, str(e.path) if result is not None else f"MISS:{e.path}")

        self._core.tasks.submit(
            operation="Thumbnail", title=f"Thumb {e.name}", fn=_run, source=str(e.path),
            category="inspect", persist=False, retryable=False, on_done=_done,
        )

    def _request_duration(self, e: FileEntry) -> None:
        key = str(e.path)
        if key in self._durations or ("D:" + key) in self._pending:
            return
        self._pending.add("D:" + key)

        def _run(_ctx):
            d = probe_duration(e.path)
            self._durations[key] = d if d is not None else -1.0
            return d

        def _done(_rec, _result):
            if is_qt_valid(self):
                safe_emit(self, self._meta_done, key)

        self._core.tasks.submit(
            operation="Probe", title=f"Duration {e.name}", fn=_run, source=key,
            category="inspect", persist=False, retryable=False, on_done=_done,
        )

    def _start_hover_preview(self) -> None:
        key = self._hover_key
        if not key or key in self._hover_frames or key in self._hover_pending:
            return
        path = Path(key)
        if not path.is_file():
            return
        self._hover_pending.add(key)
        duration = self._durations.get(key) or 0.0
        if duration <= 0:
            probed = probe_duration(path)
            duration = probed or 0.0
            self._durations[key] = duration if probed else -1.0
        at = max(0.5, duration * 0.25) if duration > 1.5 else 0.0

        def _run(_ctx):
            return self._core.thumbnails.extract_video_frame_at(path, at, size_px=640)

        def _done(_rec, result):
            if is_qt_valid(self):
                safe_emit(self, self._hover_done, key if result is not None else f"MISS:{key}")

        self._core.tasks.submit(
            operation="Preview", title=f"Preview {path.name}", fn=_run, source=key,
            category="inspect", persist=False, retryable=False, on_done=_done,
        )

    def _on_hover_done(self, key: str) -> None:
        if key.startswith("MISS:"):
            self._hover_pending.discard(key[5:])
            self._hover_frames[key[5:]] = QPixmap()
        else:
            self._hover_pending.discard(key)
            duration = self._durations.get(key) or 0.0
            at = max(0.5, duration * 0.25) if duration > 1.5 else 0.0
            cached = self._core.thumbnails.get_cached(Path(key), 640, extra=f"frame@{round(at, 1):.1f}")
            self._hover_frames[key] = QPixmap(str(cached)) if cached is not None else QPixmap()
        self.viewport().update()

    def _relayout_and_update(self) -> None:
        self._relayout()
        self.viewport().update()

    def _on_thumb_done(self, key: str) -> None:
        if key.startswith("MISS:"):
            self._pending.discard(key[5:])
            self._missing.add(key[5:])
        else:
            self._pending.discard(key)
            self._pix.pop(key, None)
        self._layout_timer.start(40)
        self.viewport().update()

    def _on_meta_done(self, key: str) -> None:
        self._pending.discard("D:" + key)
        self.viewport().update()

    # ---- painting -------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        tokens = self._core.themes.current_tokens()
        colors = tokens.colors
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        off = self.verticalScrollBar().value()
        p.translate(0, -off)
        view = QRect(0, off, self.viewport().width(), self.viewport().height())
        muted = QColor(colors.text_secondary) if hasattr(colors, "text_secondary") else QColor("#888")
        text_c = QColor(colors.text_primary) if hasattr(colors, "text_primary") else QColor("#ddd")
        accent = QColor(colors.accent)
        placeholder = QColor(accent)
        placeholder.setAlpha(36)
        bold = QFont(self.font())
        bold.setBold(True)
        for text, rect in self._headers:
            if not rect.intersects(view):
                continue
            p.setFont(bold)
            p.setPen(muted)
            p.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text.upper())
        p.setFont(self.font())
        fm = QFontMetrics(self.font())
        for t in self._tiles:
            full = t.rect if t.title_rect is None else t.rect.united(t.title_rect)
            if not full.intersects(view):
                continue
            e = self._entries[t.row]
            sel = t.row in self._selected
            radius = float(self._cfg("media_corner_radius", 8))
            path = QPainterPath()
            path.addRoundedRect(QRectF(t.rect), radius, radius)
            if t.kind in ("folder", "other"):
                p.fillPath(path, placeholder if not sel else accent)
                p.setPen(text_c if not sel else QColor("white"))
                label = ("\u25B8 " if t.kind == "folder" else "") + e.name
                p.drawText(t.rect.adjusted(12, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter,
                           fm.elidedText(label, Qt.TextElideMode.ElideMiddle, t.rect.width() - 22))
            else:
                p.save()
                p.setClipPath(path)
                pm = self._hover_frames.get(str(e.path)) if t.row == self._hover else None
                if pm is not None and pm.isNull():
                    pm = None
                if pm is None:
                    pm = self._pixmap_for(e)
                if pm is not None:
                    self._draw_letterboxed(p, t.rect, pm)
                else:
                    p.fillRect(t.rect, placeholder)
                p.restore()
                if t.kind == "video":
                    self._paint_video_extras(p, t, e, fm, text_c, muted)
                elif t.row == self._hover:
                    self._paint_photo_hover(p, t, e, fm)
            if sel and t.kind in ("photo", "video"):
                tint = QColor(accent)
                tint.setAlpha(60)
                p.fillPath(path, tint)
                badge = QRect(t.rect.left() + 8, t.rect.top() + 8, 22, 22)
                p.setBrush(accent)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(badge)
                p.setPen(QPen(QColor("white"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawLine(badge.left() + 6, badge.center().y() + 1, badge.left() + 10, badge.center().y() + 5)
                p.drawLine(badge.left() + 10, badge.center().y() + 5, badge.left() + 17, badge.center().y() - 4)
            if sel or t.row == self._hover:
                p.setPen(QPen(accent, 3 if sel else 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(t.rect).adjusted(1, 1, -1, -1), radius, radius)
        p.end()

    def _draw_letterboxed(self, p: QPainter, rect: QRect, pm: QPixmap) -> None:
        """Show the whole frame: soft backdrop plus the picture fitted inside."""
        fill = pm.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                         Qt.TransformationMode.FastTransformation)
        p.save()
        p.setOpacity(0.35)
        p.drawPixmap(rect.topLeft(), fill,
                     QRect((fill.width() - rect.width()) // 2, (fill.height() - rect.height()) // 2,
                           rect.width(), rect.height()))
        p.restore()
        p.fillRect(rect, QColor(0, 0, 0, 70))
        fit = pm.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        x = rect.left() + (rect.width() - fit.width()) // 2
        y = rect.top() + (rect.height() - fit.height()) // 2
        p.drawPixmap(x, y, fit)

    def _paint_photo_hover(self, p: QPainter, t: _Tile, e: FileEntry, fm: QFontMetrics) -> None:
        if not bool(self._cfg("media_show_dimensions", True)):
            return
        dims = self._dims.get(str(e.path))
        bar = QRect(t.rect.left(), t.rect.bottom() - 24, t.rect.width(), 24)
        p.fillRect(bar, QColor(0, 0, 0, 150))
        p.setPen(QColor("white"))
        right = f"{dims[0]} x {dims[1]}" if dims and dims[0] else ""
        rw = fm.horizontalAdvance(right) + 8 if right else 0
        name_w = max(20, bar.width() - 16 - rw)
        p.drawText(bar.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   fm.elidedText(e.name, Qt.TextElideMode.ElideMiddle, name_w))
        if right and rw + 40 < bar.width():
            p.drawText(bar.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, right)

    def _paint_video_extras(self, p: QPainter, t: _Tile, e: FileEntry, fm, text_c: QColor, muted: QColor) -> None:
        # Play mark on hover
        if t.row == self._hover:
            c = t.rect.center()
            p.setBrush(QColor(0, 0, 0, 150))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(c, 24, 24)
            tri = QPainterPath()
            tri.moveTo(c.x() - 7, c.y() - 11)
            tri.lineTo(c.x() - 7, c.y() + 11)
            tri.lineTo(c.x() + 12, c.y())
            tri.closeSubpath()
            p.fillPath(tri, QColor("white"))
        # Duration badge
        if bool(self._cfg("media_show_duration", True)):
            key = str(e.path)
            self._request_duration(e)
            d = self._durations.get(key)
            if d is not None and d >= 0:
                text = format_clock(d)
                bw = fm.horizontalAdvance(text) + 12
                badge = QRect(t.rect.right() - bw - 6, t.rect.bottom() - 22, bw, 18)
                p.setBrush(QColor(0, 0, 0, 200))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(badge, 4, 4)
                p.setPen(QColor("white"))
                p.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
        # Title below the card
        if t.title_rect is not None:
            p.setPen(text_c)
            p.drawText(t.title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                       fm.elidedText(e.name, Qt.TextElideMode.ElideRight, t.title_rect.width() - 4))

    # ---- interaction ---------------------------------------------
    def _tile_at(self, pos: QPoint) -> int:
        y = pos.y() + self.verticalScrollBar().value()
        pt = QPoint(pos.x(), y)
        for t in self._tiles:
            if t.rect.contains(pt) or (t.title_rect is not None and t.title_rect.contains(pt)):
                return t.row
        return -1

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if (event.buttons() & Qt.MouseButton.LeftButton and self._press_pos is not None and self._selected
                and (event.position().toPoint() - self._press_pos).manhattanLength() > QApplication.startDragDistance()):
            self._start_drag()
            return
        row = self._tile_at(event.position().toPoint())
        if row != self._hover:
            self._hover = row
            self.viewport().update()
            self._hover_key = ""
            self._hover_timer.stop()
            if row >= 0 and bool(self._cfg("hover_open", False)) and row not in self._selected:
                self._selected = {row}
                self._current = row
                self.selection_changed.emit()
            if row >= 0:
                QToolTip.showText(event.globalPosition().toPoint(), self._entries[row].name, self)
                if (self._entries[row].category == "video"
                        and bool(self._cfg("media_video_hover_preview", True))):
                    self._hover_key = str(self._entries[row].path)
                    self._hover_timer.start(int(self._cfg("media_hover_delay_ms", 450)))

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = -1
        self.viewport().update()

    def _start_drag(self) -> None:
        from PySide6.QtCore import QMimeData, QUrl
        from PySide6.QtGui import QDrag

        entries = self.selected_entries()
        if not entries:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(e.path)) for e in entries])
        drag = QDrag(self)
        drag.setMimeData(mime)
        pm = self._pix.get(str(entries[0].path))
        if pm is not None:
            drag.setPixmap(pm.scaledToWidth(96, Qt.TransformationMode.SmoothTransformation))
        self._press_pos = None
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._press_pos = event.position().toPoint()
        self.setFocus()
        row = self._tile_at(event.position().toPoint())
        mods = event.modifiers()
        if event.button() == Qt.MouseButton.RightButton:
            if row >= 0 and row not in self._selected:
                self._selected = {row}
                self._current = row
                self.selection_changed.emit()
                self.viewport().update()
            gp = event.globalPosition().toPoint()
            if row >= 0:
                self.context_requested.emit(gp, self.selected_entries())
            else:
                self.empty_context_requested.emit(gp)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if row < 0:
            if not (mods & Qt.KeyboardModifier.ControlModifier):
                self._selected.clear()
        elif mods & Qt.KeyboardModifier.ControlModifier:
            self._selected ^= {row}
        elif mods & Qt.KeyboardModifier.ShiftModifier and self._current >= 0:
            lo, hi = sorted((self._current, row))
            self._selected = set(range(lo, hi + 1))
        else:
            self._selected = {row}
        if row >= 0:
            self._current = row
        self.selection_changed.emit()
        self.viewport().update()
        # "Select on hover, open on single click": a plain click opens the item
        if (row >= 0 and bool(self._cfg("hover_open", False))
                and not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))):
            self.entry_activated.emit(self._entries[row])

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if bool(self._cfg("hover_open", False)):
            return
        row = self._tile_at(event.position().toPoint())
        if row >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.entry_activated.emit(self._entries[row])

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._current >= 0:
            self.entry_activated.emit(self._entries[self._current])
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down) and self._entries:
            order = [t.row for t in self._tiles]
            pos = order.index(self._current) if self._current in order else -1
            step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -4, Qt.Key.Key_Down: 4}[key]
            pos = max(0, min(len(order) - 1, pos + step if pos >= 0 else 0))
            self._current = order[pos]
            self._selected = {self._current}
            tile = next(t for t in self._tiles if t.row == self._current)
            self.ensureVisible_rect(tile.rect)
            self.selection_changed.emit()
            self.viewport().update()
            return
        if key == Qt.Key.Key_A and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.select_all()
            return
        super().keyPressEvent(event)

    def ensureVisible_rect(self, rect: QRect) -> None:  # noqa: N802
        bar = self.verticalScrollBar()
        if rect.top() < bar.value() + 8:
            bar.setValue(rect.top() - 12)
        elif rect.bottom() > bar.value() + self.viewport().height() - 8:
            bar.setValue(rect.bottom() - self.viewport().height() + 12)
