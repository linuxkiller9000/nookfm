"""Universal drag-and-drop helpers shared across file views, tabs, breadcrumbs, sidebars, inspector, and ffc."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable


def resolve_drop_operation(ctrl_held: bool, shift_held: bool, alt_held: bool, sources: Iterable[Path], target_dir: Path) -> str:
    """Determine 'copy', 'move', or 'symlink' from keyboard modifiers and filesystem boundary."""
    if alt_held:
        return "symlink"
    if ctrl_held:
        return "copy"
    if shift_held:
        return "move"
    # Default: move on same filesystem device, copy across different mounts/filesystems
    try:
        dst_dev = target_dir.resolve().stat().st_dev
        for src in sources:
            if not src.exists():
                continue
            src_anchor = src.resolve() if src.is_dir() else src.parent.resolve()
            if src_anchor.stat().st_dev != dst_dev:
                return "copy"
    except OSError:
        return "copy"
    return "move"


def can_drop_onto_directory(sources: list[Path], target_dir: Path, operation: str = "move") -> bool:
    """Validate that dropping sources into target_dir is safe and non-circular."""
    if not sources or not target_dir.is_dir():
        return False
    try:
        target_res = target_dir.resolve()
    except OSError:
        return False

    valid_any = False
    for src in sources:
        try:
            src_res = src.resolve()
        except OSError:
            continue
        if src_res == target_res:
            return False
        if src_res.is_dir():
            try:
                target_res.relative_to(src_res)
                return False  # cannot drop folder into its own descendant
            except ValueError:
                pass
        if operation == "move" and src.parent.resolve() == target_res:
            continue
        valid_any = True
    return valid_any


def can_spring_hover_directory(sources: list[Path], target_dir: Path) -> bool:
    """Validate whether hovering a dragged item over target_dir may spring-open it."""
    if not sources or not target_dir.is_dir():
        return False
    try:
        target_res = target_dir.resolve()
    except OSError:
        return False

    for src in sources:
        try:
            src_res = src.resolve()
        except OSError:
            continue
        if src_res == target_res:
            return False
        if src_res.is_dir():
            try:
                target_res.relative_to(src_res)
                return False  # Do not spring-open a dragged folder's own subtree
            except ValueError:
                pass
    return True


def extract_local_paths_from_mime(mime_data) -> list[Path]:
    """Extract deduplicated local filesystem paths from QMimeData URLs."""
    if mime_data is None or not mime_data.hasUrls():
        return []
    seen: set[Path] = set()
    out: list[Path] = []
    for url in mime_data.urls():
        if url.isLocalFile():
            p = Path(url.toLocalFile())
            if p not in seen and p.exists():
                seen.add(p)
                out.append(p)
    return out


def make_uri_mime_data(paths: list[Path]):
    """Build QMimeData carrying text/uri-list for cross-widget and external desktop D&D."""
    from PySide6.QtCore import QMimeData, QUrl

    mime = QMimeData()
    seen: set[str] = set()
    urls: list[QUrl] = []
    for p in paths:
        s = str(p)
        if s not in seen:
            seen.add(s)
            urls.append(QUrl.fromLocalFile(s))
    mime.setUrls(urls)
    return mime


def create_spring_hover_controller_qt():
    """Return reusable SpringHoverController QObject lazily so core helpers stay Qt-free."""
    from PySide6.QtCore import QObject, QTimer

    from nookfm.ui.layouts import clamp_spring_hover_delay
    from nookfm.ui.qt_safety import is_qt_valid, mark_alive, mark_destroyed

    class SpringHoverController(QObject):
        """Reusable Thunar-style spring-loaded drag-hover timer with generation guards."""

        def __init__(self, owner, delay_fn, on_trigger) -> None:
            super().__init__(owner)
            mark_alive(self)
            self._owner = owner
            self._delay_fn = delay_fn
            self._on_trigger = on_trigger
            self._hovered_key = None
            self._payload = None
            self._epoch = 0
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._fire)

        @property
        def hovered_key(self):
            return self._hovered_key

        def arm(self, key, payload=None, delay_override_ms: int | None = None) -> None:
            if not is_qt_valid(self) or not is_qt_valid(self._owner):
                return
            if key is None:
                self.cancel()
                return
            if key == self._hovered_key and self._timer.isActive():
                self._payload = payload
                return
            self._hovered_key = key
            self._payload = payload
            self._epoch += 1
            raw_delay = delay_override_ms if delay_override_ms is not None else self._delay_fn()
            delay = clamp_spring_hover_delay(raw_delay)
            self._timer.start(delay)

        def cancel(self) -> None:
            self._epoch += 1
            self._hovered_key = None
            self._payload = None
            if is_qt_valid(self) and is_qt_valid(self._timer):
                self._timer.stop()

        def cleanup(self) -> None:
            self.cancel()
            mark_destroyed(self)

        def _fire(self) -> None:
            if not is_qt_valid(self) or not is_qt_valid(self._owner):
                return
            key = self._hovered_key
            payload = self._payload
            expected_epoch = self._epoch
            self._hovered_key = None
            self._payload = None
            if key is None or expected_epoch != self._epoch:
                return
            self._on_trigger(key, payload)

    return SpringHoverController
