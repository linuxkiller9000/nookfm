"""Per-tab navigation history and recent locations."""

from __future__ import annotations

from pathlib import Path
from typing import Optional


class NavigationHistory:
    """Back/forward/up stack for a single browser tab."""

    def __init__(self, initial: Optional[Path] = None, max_depth: int = 100) -> None:
        self._stack: list[Path] = []
        self._index: int = -1
        self._max_depth = max_depth
        if initial is not None:
            self.push(initial)

    @property
    def current(self) -> Optional[Path]:
        if 0 <= self._index < len(self._stack):
            return self._stack[self._index]
        return None

    def can_back(self) -> bool:
        return self._index > 0

    def can_forward(self) -> bool:
        return 0 <= self._index < len(self._stack) - 1

    def push(self, path: Path) -> None:
        resolved = path
        if self.current == resolved:
            return
        if self._index < len(self._stack) - 1:
            self._stack = self._stack[: self._index + 1]
        self._stack.append(resolved)
        if len(self._stack) > self._max_depth:
            overflow = len(self._stack) - self._max_depth
            self._stack = self._stack[overflow:]
        self._index = len(self._stack) - 1

    def back(self) -> Optional[Path]:
        if not self.can_back():
            return None
        self._index -= 1
        return self._stack[self._index]

    def forward(self) -> Optional[Path]:
        if not self.can_forward():
            return None
        self._index += 1
        return self._stack[self._index]

    def recent_locations(self, limit: int = 15) -> list[Path]:
        seen: set[Path] = set()
        out: list[Path] = []
        for p in reversed(self._stack):
            if p not in seen:
                seen.add(p)
                out.append(p)
            if len(out) >= limit:
                break
        return out
