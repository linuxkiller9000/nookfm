"""A physical keyboard map that lights up the keys a shortcut uses.

The drawing is deliberately plain: real key shapes in a real ANSI arrangement, so
a binding reads as "Ctrl + Shift + F" on the keyboard rather than as text.
"""

from __future__ import annotations

from typing import Iterable, Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

# ANSI layout, row by row. Wide keys carry a width factor as (label, width).
KEY_ROWS: tuple[tuple[tuple[str, float], ...], ...] = (
    (("Esc", 1.0), ("F1", 1.0), ("F2", 1.0), ("F3", 1.0), ("F4", 1.0), ("F5", 1.0), ("F6", 1.0),
     ("F7", 1.0), ("F8", 1.0), ("F9", 1.0), ("F10", 1.0), ("F11", 1.0), ("F12", 1.0)),
    (("`", 1.0), ("1", 1.0), ("2", 1.0), ("3", 1.0), ("4", 1.0), ("5", 1.0), ("6", 1.0), ("7", 1.0),
     ("8", 1.0), ("9", 1.0), ("0", 1.0), ("-", 1.0), ("=", 1.0), ("Backspace", 2.0)),
    (("Tab", 1.5), ("Q", 1.0), ("W", 1.0), ("E", 1.0), ("R", 1.0), ("T", 1.0), ("Y", 1.0), ("U", 1.0),
     ("I", 1.0), ("O", 1.0), ("P", 1.0), ("[", 1.0), ("]", 1.0), ("\\", 1.5)),
    (("Caps", 1.75), ("A", 1.0), ("S", 1.0), ("D", 1.0), ("F", 1.0), ("G", 1.0), ("H", 1.0), ("J", 1.0),
     ("K", 1.0), ("L", 1.0), (";", 1.0), ("'", 1.0), ("Enter", 2.25)),
    (("Shift", 2.25), ("Z", 1.0), ("X", 1.0), ("C", 1.0), ("V", 1.0), ("B", 1.0), ("N", 1.0), ("M", 1.0),
     (",", 1.0), (".", 1.0), ("/", 1.0), ("Shift", 2.75)),
    (("Ctrl", 1.25), ("Super", 1.25), ("Alt", 1.25), ("Space", 6.25), ("Alt", 1.25), ("Ctrl", 1.25),
     ("Del", 1.0), ("←", 1.0), ("↑", 1.0), ("↓", 1.0), ("→", 1.0)),
)

_ALIASES = {
    "CONTROL": "CTRL",
    "CTL": "CTRL",
    "META": "SUPER",
    "WIN": "SUPER",
    "CMD": "SUPER",
    "COMMAND": "SUPER",
    "OPTION": "ALT",
    "ESCAPE": "ESC",
    "RETURN": "ENTER",
    "DEL": "DELETE",
    "INS": "INSERT",
    "PGUP": "PAGEUP",
    "PGDOWN": "PAGEDOWN",
    " ": "SPACE",
}

MODIFIER_KEYS = {"CTRL", "SHIFT", "ALT", "SUPER"}


def normalize_key(token: str) -> str:
    """One canonical spelling per physical key, so the map can light it up."""
    raw = (token or "").strip()
    if not raw:
        return ""
    upper = raw.upper()
    upper = _ALIASES.get(upper, upper)
    if len(raw) == 1:
        return raw.upper()
    return upper


def keys_from_sequence(sequence: str) -> set[str]:
    """Every key a QKeySequence string presses, modifiers included."""
    keys: set[str] = set()
    for part in str(sequence or "").replace("+", "+").split("+"):
        token = normalize_key(part)
        if token:
            keys.add(token)
    return keys


def describe_sequence(sequence: str) -> str:
    """A binding written the way a person says it: Ctrl + Shift + F."""
    keys = [normalize_key(p) for p in str(sequence or "").split("+") if p.strip()]
    pretty = []
    for key in keys:
        pretty.append(key.capitalize() if len(key) > 1 else key.upper())
    return " + ".join(pretty)


def find_conflicts(bindings: dict[str, str]) -> dict[str, list[str]]:
    """Action ids that share a key sequence, keyed by that sequence."""
    seen: dict[str, list[str]] = {}
    for action_id, sequence in bindings.items():
        normalized = "+".join(sorted(keys_from_sequence(sequence)))
        if not normalized:
            continue
        seen.setdefault(normalized, []).append(action_id)
    return {seq: ids for seq, ids in seen.items() if len(ids) > 1}


def covered_keys(bindings: Iterable[str]) -> set[str]:
    """All keys any of these bindings touches, for the map's overview mode."""
    keys: set[str] = set()
    for sequence in bindings:
        keys |= keys_from_sequence(sequence)
    return keys


class KeyboardMap(QWidget):
    """Paints the layout and lights the active keys."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._active: set[str] = set()
        self._accent = "#38bdf8"
        self._is_dark = True
        self.setMinimumHeight(150)
        self.setObjectName("KeyboardMap")

    def set_active_keys(self, keys: Iterable[str]) -> None:
        self._active = {normalize_key(k) for k in keys if k}
        self.update()

    def active_keys(self) -> set[str]:
        return set(self._active)

    def set_colors(self, accent: str, is_dark: bool) -> None:
        self._accent = accent or "#38bdf8"
        self._is_dark = bool(is_dark)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg = QColor("#0f1622" if self._is_dark else "#eef3f9")
        painter.fillRect(self.rect(), bg)
        pad = 8.0
        gap = 3.0
        widest = max(sum(f for _, f in row) for row in KEY_ROWS)
        longest = max(len(row) for row in KEY_ROWS)
        unit_x = (self.width() - 2 * pad - gap * (longest - 1)) / widest
        unit_y = (self.height() - 2 * pad - gap * (len(KEY_ROWS) - 1)) / len(KEY_ROWS)
        unit = max(10.0, min(unit_x, unit_y))
        radius = max(3.0, unit * 0.16)
        font = QFont(painter.font())
        font.setPixelSize(max(7, int(unit * 0.34)))
        font.setBold(True)

        idle = QColor("#1c2635" if self._is_dark else "#ffffff")
        idle_border = QColor("#2c3a4d" if self._is_dark else "#cfdae7")
        label_idle = QColor("#9fb0c4" if self._is_dark else "#4c5d70")
        accent = QColor(self._accent)
        accent_text = QColor("#0b1220")

        y = pad
        for row in KEY_ROWS:
            x = pad
            for label, width_factor in row:
                key_w = unit * width_factor + (gap * (width_factor - 1) if width_factor > 1 else 0)
                rect = QRectF(x, y, key_w, unit)
                lit = normalize_key(label) in self._active
                painter.setPen(QPen(accent if lit else idle_border, 1.0))
                painter.setBrush(accent if lit else idle)
                painter.drawRoundedRect(rect, radius, radius)
                painter.setFont(font)
                painter.setPen(accent_text if lit else label_idle)
                text = label if len(label) <= 2 else label[:5]
                painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
                x += key_w + gap
            y += unit + gap
        painter.end()
