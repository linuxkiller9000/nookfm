"""Long file and folder names: elide keeping the extension, wrap, and a hover overlay or tooltip.

Setting `files.name_display`:
  expand   short names as before; hovering a cut-off name shows the full name in a floating box
           over the neighbours (nothing moves), the default
  tooltip  cut-off names show the full name in a tooltip after a short delay
  wrap     grid names wrap to up to 3 lines, then elide in the middle keeping the extension
  middle   names elide in the middle and keep the extension (report.final.pdf -> rep...nal.pdf)
`files.name_tooltip` adds the tooltip to every mode, `files.name_hover_delay_ms` is its delay.
"""

from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QLabel, QStyledItemDelegate, QToolTip, QWidget

MODES = ("expand", "tooltip", "wrap", "middle")
MODE_LABELS = {
    "expand": "Expand over neighbours on hover",
    "tooltip": "Tooltip with the full name",
    "wrap": "Wrap to 3 lines (grid), then shorten in the middle",
    "middle": "Shorten in the middle, keep the extension",
}


def name_mode(config: Any) -> str:
    mode = str(config.get("files.name_display", "expand"))
    return mode if mode in MODES else "expand"


def split_ext(name: str) -> tuple[str, str]:
    stem, ext = os.path.splitext(name)
    if ext and len(ext) <= 9 and stem:
        s2, e2 = os.path.splitext(stem)
        if e2 and len(e2) <= 5 and e2.lower() in (".tar",):
            return s2, e2 + ext
        return stem, ext
    return name, ""


def elide_keep_ext(fm: QFontMetrics, name: str, width: int) -> str:
    """Shorten the middle of the name so the extension stays readable."""
    if width <= 0 or fm.horizontalAdvance(name) <= width:
        return name
    stem, ext = split_ext(name)
    room = width - fm.horizontalAdvance(ext)
    if not ext or room < fm.horizontalAdvance("...") * 2:
        return fm.elidedText(name, Qt.TextElideMode.ElideMiddle, width)
    return fm.elidedText(stem, Qt.TextElideMode.ElideMiddle, room) + ext


def wrap_name_lines(fm: QFontMetrics, name: str, width: int, max_lines: int) -> list[str]:
    """Break a name into at most `max_lines` lines, preferring breaks after _ - . and spaces."""
    if max_lines <= 1 or width <= 0:
        return [elide_keep_ext(fm, name, width)]
    lines: list[str] = []
    rest = name
    while rest and len(lines) < max_lines:
        if fm.horizontalAdvance(rest) <= width:
            lines.append(rest)
            rest = ""
            break
        if len(lines) == max_lines - 1:
            lines.append(elide_keep_ext(fm, rest, width))
            rest = ""
            break
        cut = 0
        for i in range(1, len(rest) + 1):
            if fm.horizontalAdvance(rest[:i]) > width:
                break
            cut = i
        cut = max(1, cut)
        brk = max((rest.rfind(c, 0, cut) for c in " _-."), default=-1)
        if brk >= cut // 2:
            cut = brk + 1
        lines.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    return lines or [name]


class NameColumnDelegate(QStyledItemDelegate):
    """List and detail rows: the name keeps its extension when it has to be shortened."""

    def __init__(self, config: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        if index.column() != 0 or not option.text:
            return
        if name_mode(self._config) == "tooltip":
            return
        deco = option.decorationSize.width() + 14 if not option.icon.isNull() else 6
        avail = option.rect.width() - deco - 10
        if avail > 20:
            option.text = elide_keep_ext(option.fontMetrics, option.text, avail)


class NameHoverOverlay(QLabel):
    """Floating box with the full name. It never takes the mouse and never moves other items."""

    def __init__(self, viewport: QWidget) -> None:
        super().__init__(viewport)
        self.setWordWrap(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.hide()
        self._bg = QColor("#222831")
        self._edge = QColor("#4a5568")
        self._fg = QColor("#e5e7eb")

    def set_colors(self, bg: str, edge: str, fg: str) -> None:
        self._bg, self._edge, self._fg = QColor(bg), QColor(edge), QColor(fg)
        self.setStyleSheet(f"color: {fg}; background: transparent; padding: 5px 8px;")

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(self._edge, 1.0))
        p.setBrush(self._bg)
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)
        p.end()
        super().paintEvent(event)

    def show_name(self, text: str, anchor: QRect, viewport: QRect, centered: bool) -> None:
        fm = self.fontMetrics()
        max_w = max(120, min(viewport.width() - 8, 320 if centered else viewport.width() - anchor.x() - 4))
        want = fm.horizontalAdvance(text) + 22
        w = max(anchor.width() if centered else 0, min(max_w, want))
        w = min(w, max_w)
        self.setFixedWidth(w)
        self.setText(self._breakable(text))
        self.setFixedHeight(self.heightForWidth(w) if self.hasHeightForWidth() else self.sizeHint().height())
        x = anchor.center().x() - w // 2 if centered else anchor.x() - 4
        x = max(4, min(x, viewport.width() - w - 4))
        y = anchor.y()
        if y + self.height() > viewport.height() - 2:
            y = max(2, viewport.height() - self.height() - 2)
        self.move(x, y)
        self.show()
        self.raise_()

    @staticmethod
    def _breakable(text: str) -> str:
        out, run = [], 0
        for ch in text:
            out.append(ch)
            run += 1
            if ch in "_-. /" or run >= 14:
                out.append("\u200b")
                run = 0
        return "".join(out)


class NameHoverController(QObject):
    """Watches one item view; shows the overlay or tooltip for names that are cut off."""

    def __init__(self, view: QAbstractItemView, config: Any, tokens_fn, grid: bool, parent: QObject | None = None) -> None:
        super().__init__(parent or view)
        self._view = view
        self._config = config
        self._tokens_fn = tokens_fn
        self._grid = grid
        self._index = None
        self._overlay = NameHoverOverlay(view.viewport())
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show_tooltip)
        view.viewport().installEventFilter(self)
        view.verticalScrollBar().valueChanged.connect(lambda _v: self.hide())
        view.viewportEntered.connect(self.hide)

    def hide(self) -> None:
        self._index = None
        self._timer.stop()
        self._overlay.hide()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Leave, QEvent.Type.Wheel, QEvent.Type.MouseButtonPress):
            self.hide()
        return False

    # ---- geometry helpers ----
    def _label_rect(self, index) -> QRect:
        rect = self._view.visualRect(index)
        if self._grid:
            r = rect.adjusted(3, 3, -3, -3)
            top = r.y() + 8 + self._icon_size() + 4
            return QRect(r.x() + 6, top, r.width() - 12, max(10, r.bottom() - top - 6))
        deco = self._view.iconSize().width() + 10
        return QRect(rect.x() + deco, rect.y(), max(10, self._column_width(index) - deco - 6), rect.height())

    def _icon_size(self) -> int:
        d = self._view.itemDelegate()
        return int(getattr(d, "_icon_size", 56))

    def _column_width(self, index) -> int:
        try:
            return self._view.columnWidth(0)
        except Exception:
            return self._view.visualRect(index).width()

    def _is_cut(self, name: str, index) -> bool:
        fm = self._view.fontMetrics()
        rect = self._label_rect(index)
        if self._grid:
            lines = getattr(self._view.itemDelegate(), "_label_lines", 2)
            if name_mode(self._config) == "wrap":
                lines = 3
            shown = wrap_name_lines(fm, name, rect.width(), lines)
            return "".join(shown).replace(" ", "") != name.replace(" ", "")
        return fm.horizontalAdvance(name) > rect.width()

    # ---- hover entry point ----
    def hovered(self, index) -> None:
        if not index.isValid():
            self.hide()
            return
        if self._index is not None and self._index == index:
            return
        self.hide()
        name = str(index.sibling(index.row(), 0).data(Qt.ItemDataRole.EditRole) or "")
        if not name or not self._is_cut(name, index.sibling(index.row(), 0)):
            return
        self._index = index
        mode = name_mode(self._config)
        if mode == "expand":
            self._show_overlay(name, index.sibling(index.row(), 0))
        elif bool(self._config.get("files.name_tooltip", True)) or mode == "tooltip":
            self._timer.start(max(0, int(self._config.get("files.name_hover_delay_ms", 250))))

    def _show_overlay(self, name: str, index) -> None:
        c = self._tokens_fn().colors
        self._overlay.set_colors(c.bg_elevated, c.accent, c.text_primary)
        anchor = self._label_rect(index) if self._grid else self._view.visualRect(index)
        if not self._grid:
            anchor = QRect(anchor.x() + self._view.iconSize().width() + 8, anchor.y() - 2, anchor.width(), anchor.height())
        self._overlay.show_name(name, anchor, self._view.viewport().rect(), centered=self._grid)

    def _show_tooltip(self) -> None:
        idx = self._index
        if idx is None or not idx.isValid():
            return
        text = idx.sibling(idx.row(), 0).data(Qt.ItemDataRole.ToolTipRole) or idx.sibling(idx.row(), 0).data(Qt.ItemDataRole.EditRole)
        pos = self._view.viewport().mapToGlobal(self._view.visualRect(idx).bottomLeft() + QPoint(8, 4))
        QToolTip.showText(pos, str(text), self._view.viewport())
