"""Card thumbnails for shortcut files and git repositories.

A card replaces the generic file icon in the file area: a link card names the site
and the path it opens, a repo card names the branch and how much is uncommitted.
Everything is painted locally, so nothing here waits on the network or on an icon
pack that may not carry the right symbol.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap

MIN_CARD_SIZE = 44
COMPACT_BELOW = 84

_DARK = {"card": "#1b2432", "border": "#2f3d51", "title": "#e9eff8", "muted": "#94a4b9", "chip": "#243244"}
_LIGHT = {"card": "#f8fbfe", "border": "#d6e0ec", "title": "#12202f", "muted": "#5a6a7c", "chip": "#e7eff8"}
_ALERT = "#f97316"


def cards_supported(size_px: int) -> bool:
    """Cards need room for a glyph and a name; list icons keep the plain icon."""
    return int(size_px) >= MIN_CARD_SIZE


def is_compact(size_px: int) -> bool:
    return int(size_px) < COMPACT_BELOW


def _colors(is_dark: bool) -> dict[str, str]:
    return _DARK if is_dark else _LIGHT


def _elide(painter: QPainter, text: str, width: float) -> str:
    metrics = QFontMetrics(painter.font())
    return metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, int(max(10, width)))


def _base(size: int, accent: str, is_dark: bool) -> tuple[QPixmap, QPainter, QRectF, dict[str, str]]:
    colors = _colors(is_dark)
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    margin = max(2.0, size * 0.045)
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    radius = size * 0.11
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors["card"]))
    painter.drawPath(shape)
    painter.setPen(QPen(QColor(colors["border"]), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(shape)
    strip_h = max(3.0, size * 0.055)
    painter.setClipPath(shape)
    painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), strip_h), QColor(accent))
    painter.setClipping(False)
    return pix, painter, rect, colors


def _paint_link_glyph(painter: QPainter, box: QRectF, accent: str) -> None:
    """Two interlocking chain halves, drawn rather than borrowed from a pack."""
    painter.save()
    painter.translate(box.center())
    painter.rotate(-45.0)
    width = box.width() * 0.46
    height = box.height() * 0.28
    radius = height / 2
    pen = QPen(QColor(accent), max(1.4, box.width() * 0.12))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    gap = width * 0.62
    painter.drawRoundedRect(QRectF(-width / 2 - gap, -height / 2, width, height), radius, radius)
    painter.drawRoundedRect(QRectF(-width / 2 + gap, -height / 2, width, height), radius, radius)
    painter.restore()


def _paint_branch_glyph(painter: QPainter, box: QRectF, accent: str) -> None:
    """A branch: two commits on one line, one commit hanging off it."""
    painter.save()
    pen = QPen(QColor(accent), max(1.4, box.width() * 0.1))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(QColor(accent))
    r = max(1.8, box.width() * 0.1)
    left = QPointF(box.left() + r, box.center().y())
    top = QPointF(box.left() + r, box.top() + r)
    right = QPointF(box.right() - r, box.top() + r)
    painter.drawLine(QPointF(left.x(), top.y()), left)
    painter.drawLine(top, right)
    for point in (left, top, right):
        painter.drawEllipse(point, r, r)
    painter.restore()


def _draw_dot(painter: QPainter, rect: QRectF, accent: str, alert: bool, size: int) -> None:
    radius = max(2.5, size * 0.06)
    center = QPointF(rect.right() - radius * 2.0, rect.bottom() - radius * 2.0)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(_ALERT if alert else accent))
    painter.drawEllipse(center, radius, radius)


def _draw_compact(
    painter: QPainter,
    rect: QRectF,
    glyph,
    accent: str,
    colors: dict[str, str],
    size: int,
    alert: bool = False,
    dot: bool = True,
) -> None:
    """Small tiles carry the glyph and a state dot; the tile label already has the name."""
    strip = max(3.0, size * 0.055)
    glyph_px = size * 0.44
    box = QRectF(
        rect.left() + (rect.width() - glyph_px) / 2,
        rect.top() + strip + (rect.height() - strip - glyph_px) / 2,
        glyph_px,
        glyph_px,
    )
    glyph(painter, box, accent)
    if dot:
        _draw_dot(painter, rect, accent, alert, size)


def _draw_glyph(painter: QPainter, glyph, box: QRectF, accent: str) -> None:
    glyph(painter, box, accent)


def _draw_text(
    painter: QPainter,
    left: float,
    top: float,
    width: float,
    title: str,
    subtitle: str,
    colors: dict[str, str],
    size: int,
) -> None:
    title_font = QFont(painter.font())
    title_font.setPixelSize(max(9, int(size * 0.115)))
    title_font.setBold(True)
    painter.setFont(title_font)
    painter.setPen(QColor(colors["title"]))
    title_h = max(11.0, size * 0.145)
    painter.drawText(
        QRectF(left, top, width, title_h),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        _elide(painter, title, width),
    )
    if not subtitle:
        return
    sub_font = QFont(painter.font())
    sub_font.setPixelSize(max(8, int(size * 0.095)))
    sub_font.setBold(False)
    painter.setFont(sub_font)
    painter.setPen(QColor(colors["muted"]))
    sub_h = max(10.0, size * 0.125)
    painter.drawText(
        QRectF(left, top + title_h, width, sub_h),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        _elide(painter, subtitle, width),
    )


def _draw_badge(
    painter: QPainter,
    rect: QRectF,
    text: str,
    accent: str,
    colors: dict[str, str],
    size: int,
    alert: bool = False,
) -> None:
    if not text:
        return
    font = QFont(painter.font())
    font.setPixelSize(max(8, int(size * 0.09)))
    font.setBold(True)
    painter.setFont(font)
    metrics = QFontMetrics(font)
    pad_x = max(4.0, size * 0.05)
    height = max(12.0, size * 0.135)
    width = min(rect.width() - 2 * pad_x, metrics.horizontalAdvance(text) + 2 * pad_x)
    box = QRectF(rect.left() + pad_x, rect.bottom() - height - pad_x, width, height)
    colour = QColor(_ALERT if alert else accent)
    fill = QColor(colour)
    fill.setAlpha(48)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawRoundedRect(box, height / 2, height / 2)
    painter.setPen(colour)
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, _elide(painter, text, width - 2 * pad_x))


def link_card_pixmap(
    info,
    size: int,
    accent: str = "#38bdf8",
    is_dark: bool = True,
    icon: Optional[QIcon] = None,
) -> QPixmap:
    """A card naming the site a shortcut opens and the path it points at."""
    size = max(MIN_CARD_SIZE, int(size))
    pix, painter, rect, colors = _base(size, accent, is_dark)
    if is_compact(size):
        _draw_compact(painter, rect, _paint_link_glyph, accent, colors, size, dot=False)
        painter.end()
        return pix
    pad = size * 0.085
    strip = max(3.0, size * 0.055)
    top = rect.top() + strip + pad * 0.7
    glyph_px = size * 0.17
    glyph_box = QRectF(rect.left() + pad, top, glyph_px, glyph_px)
    _paint_link_glyph(painter, glyph_box, accent)
    title_left = glyph_box.right() + pad * 0.5
    title_width = rect.right() - pad - title_left
    title_font = QFont(painter.font())
    title_font.setPixelSize(max(9, int(size * 0.115)))
    title_font.setBold(True)
    painter.setFont(title_font)
    painter.setPen(QColor(colors["title"]))
    painter.drawText(
        QRectF(title_left, top, title_width, glyph_px),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        _elide(painter, (getattr(info, "repo_slug", "").split("/")[-1]) or info.label, title_width),
    )
    sub_font = QFont(painter.font())
    sub_font.setPixelSize(max(8, int(size * 0.092)))
    sub_font.setBold(False)
    painter.setFont(sub_font)
    painter.setPen(QColor(colors["muted"]))
    detail = info.target if info.target and info.target != info.host else ""
    line = f"{info.host}{detail}" if info.host else info.url
    forge = getattr(info, "forge", "")
    if forge:
        line = forge
    painter.drawText(
        QRectF(rect.left() + pad, glyph_box.bottom() + pad * 0.35, rect.width() - 2 * pad, size * 0.14),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        _elide(painter, line, rect.width() - 2 * pad),
    )
    painter.end()
    return pix


def repo_card_pixmap(
    summary,
    size: int,
    accent: str = "#38bdf8",
    is_dark: bool = True,
    icon: Optional[QIcon] = None,
    show_changes: bool = True,
) -> QPixmap:
    """A card naming the repository, its branch and how much is uncommitted."""
    size = max(MIN_CARD_SIZE, int(size))
    pix, painter, rect, colors = _base(size, accent, is_dark)
    alert = bool(summary.dirty or summary.error)
    if is_compact(size):
        _draw_compact(painter, rect, _paint_branch_glyph, accent, colors, size, alert=alert)
        painter.end()
        return pix
    pad = size * 0.085
    strip = max(3.0, size * 0.055)
    top = rect.top() + strip + pad * 0.7
    glyph_px = size * 0.2
    glyph_box = QRectF(rect.left() + pad, top, glyph_px, glyph_px)
    _paint_branch_glyph(painter, glyph_box, accent)
    text_left = glyph_box.right() + pad * 0.7
    text_width = rect.right() - pad - text_left
    branch = summary.branch or "no commits"
    if summary.tracking:
        branch = f"{branch} ({summary.tracking})"
    _draw_text(painter, text_left, top, text_width, summary.name, branch, colors, size)
    if show_changes:
        _draw_badge(painter, rect, summary.badge, accent, colors, size, alert=alert)
    painter.end()
    return pix
