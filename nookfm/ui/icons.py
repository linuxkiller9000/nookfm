"""Vector-drawn nice-l icons for folders, file categories, drives, and actions."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


@lru_cache(maxsize=64)
def category_icon(category: str, accent_hex: str = "#38bdf8", is_dark: bool = True, size: int = 48) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    accent = QColor(accent_hex)
    fg = QColor("#e2e8f0" if is_dark else "#1e293b")
    muted = QColor("#64748b" if is_dark else "#94a3b8")
    card_bg = QColor("#1f2937" if is_dark else "#ffffff")

    if category == "folder":
        tab = QPainterPath()
        w, h = float(size), float(size)
        tab.moveTo(w * 0.10, h * 0.28)
        tab.lineTo(w * 0.10, h * 0.22)
        tab.quadTo(w * 0.10, h * 0.17, w * 0.16, h * 0.17)
        tab.lineTo(w * 0.38, h * 0.17)
        tab.lineTo(w * 0.45, h * 0.25)
        tab.lineTo(w * 0.84, h * 0.25)
        tab.quadTo(w * 0.90, h * 0.25, w * 0.90, h * 0.31)
        tab.lineTo(w * 0.90, h * 0.78)
        tab.quadTo(w * 0.90, h * 0.84, w * 0.84, h * 0.84)
        tab.lineTo(w * 0.16, h * 0.84)
        tab.quadTo(w * 0.10, h * 0.84, w * 0.10, h * 0.78)
        tab.closeSubpath()

        body_col = QColor(accent)
        body_col.setAlpha(210)
        p.setPen(QPen(accent.lighter(120), max(1.0, size * 0.03)))
        p.setBrush(body_col)
        p.drawPath(tab)

        # Subtle inner highlight line
        p.setPen(QPen(QColor(255, 255, 255, 65), max(1.0, size * 0.025)))
        p.drawLine(QPointF(w * 0.14, h * 0.33), QPointF(w * 0.86, h * 0.33))
    else:
        w, h = float(size), float(size)
        rect = QRectF(w * 0.18, h * 0.10, w * 0.64, h * 0.80)
        p.setPen(QPen(muted, max(1.0, size * 0.03)))
        p.setBrush(card_bg)
        p.drawRoundedRect(rect, size * 0.10, size * 0.10)

        badge_colors = {
            "image": "#34d399",
            "video": "#a78bfa",
            "audio": "#f472b6",
            "pdf": "#f87171",
            "archive": "#fbbf24",
            "text": "#60a5fa",
            "file": "#94a3b8",
        }
        badge = QColor(badge_colors.get(category, "#94a3b8"))
        strip = QRectF(w * 0.26, h * 0.22, w * 0.48, h * 0.18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(badge)
        p.drawRoundedRect(strip, size * 0.04, size * 0.04)

        p.setPen(QPen(fg, max(1.0, size * 0.03)))
        p.drawLine(QPointF(w * 0.28, h * 0.54), QPointF(w * 0.72, h * 0.54))
        p.drawLine(QPointF(w * 0.28, h * 0.66), QPointF(w * 0.64, h * 0.66))
        p.drawLine(QPointF(w * 0.28, h * 0.78), QPointF(w * 0.52, h * 0.78))

    p.end()
    return QIcon(pix)
