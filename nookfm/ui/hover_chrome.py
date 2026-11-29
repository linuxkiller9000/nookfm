"""Hover chrome: the status bar hides until the pointer reaches the bottom edge of the window.

Polls the cursor on a light timer instead of installing an event filter, so it costs nothing
while the setting is off and cannot interfere with other widgets' events.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QPoint, QTimer
from PySide6.QtGui import QCursor

EDGE_PX = 6
HIDE_DELAY_MS = 700
POLL_MS = 120


def should_show(cursor_y: int, window_top: int, window_bottom: int, bar_height: int, inside_x: bool, currently_shown: bool) -> bool:
    """Pure rule: reveal near the bottom edge; once shown, stay while the pointer is over the bar."""
    if not inside_x:
        return False
    if currently_shown:
        return cursor_y >= window_bottom - bar_height - 2 and cursor_y <= window_bottom + 2
    return window_bottom - EDGE_PX <= cursor_y <= window_bottom + 2


class HoverChrome(QObject):
    def __init__(self, window: Any, bar: Any, enabled: Callable[[], bool]) -> None:
        super().__init__(window)
        self._window = window
        self._bar = bar
        self._enabled = enabled
        self._bar_height = max(24, bar.sizeHint().height())
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._tick)
        self._outside_ms = 0
        self.apply()

    def apply(self) -> None:
        """Start or stop according to the setting; stopping always restores the bar."""
        if self._enabled():
            self._bar_height = max(24, self._bar.sizeHint().height()) if self._bar.isVisible() else self._bar_height
            if not self._timer.isActive():
                self._timer.start()
            self._tick(first=True)
        else:
            self._timer.stop()
            self._bar.setVisible(True)

    def _tick(self, first: bool = False) -> None:
        if not self._enabled():
            return
        w = self._window
        if not w.isVisible():
            return
        pos: QPoint = QCursor.pos()
        top_left = w.mapToGlobal(QPoint(0, 0))
        top, bottom = top_left.y(), top_left.y() + w.height()
        inside_x = top_left.x() <= pos.x() <= top_left.x() + w.width()
        shown = self._bar.isVisible()
        want = should_show(pos.y(), top, bottom, self._bar_height, inside_x, shown)
        if want:
            self._outside_ms = 0
            if not shown:
                self._bar.setVisible(True)
        elif shown:
            self._outside_ms += POLL_MS
            if first or self._outside_ms >= HIDE_DELAY_MS:
                self._bar_height = max(24, self._bar.height() or self._bar_height)
                self._bar.setVisible(False)
                self._outside_ms = 0
