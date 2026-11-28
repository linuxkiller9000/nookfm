"""Desktop clipboard interoperability (URI list, GNOME/KDE cut-copy MIME, and text)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse


@dataclass
class ClipboardPayload:
    paths: list[Path]
    is_cut: bool = False


class ClipboardService:
    """Bridges QClipboard MIME data with a headless in-memory fallback for tests."""

    def __init__(self) -> None:
        self._memory_payload: Optional[ClipboardPayload] = None
        self._memory_text: str = ""

    def copy_paths(self, paths: list[Path], cut: bool = False) -> None:
        self._memory_payload = ClipboardPayload(paths=list(paths), is_cut=cut)
        self._memory_text = "\n".join(str(p) for p in paths)
        try:
            from PySide6.QtCore import QMimeData, QUrl
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is None:
                return
            mime = QMimeData()
            urls = [QUrl.fromLocalFile(str(p)) for p in paths]
            mime.setUrls(urls)
            action = "cut" if cut else "copy"
            gnome_bytes = (action + "\n" + "\n".join(u.toString() for u in urls)).encode("utf-8")
            mime.setData("x-special/gnome-copied-files", gnome_bytes)
            mime.setData("application/x-kde-cutselection", b"1" if cut else b"0")
            mime.setText("\n".join(str(p) for p in paths))
            app.clipboard().setMimeData(mime)
        except Exception:
            pass

    def copy_text(self, text: str) -> None:
        self._memory_text = text
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                app.clipboard().setText(text)
        except Exception:
            pass

    def get_paths(self) -> ClipboardPayload:
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                mime = app.clipboard().mimeData()
                if mime is not None:
                    if mime.hasFormat("x-special/gnome-copied-files"):
                        raw = bytes(mime.data("x-special/gnome-copied-files")).decode("utf-8", errors="replace")
                        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
                        if lines and lines[0] in ("cut", "copy"):
                            is_cut = lines[0] == "cut"
                            paths = [Path(unquote(urlparse(ln).path)) for ln in lines[1:] if ln.startswith("file://")]
                            if paths:
                                return ClipboardPayload(paths=paths, is_cut=is_cut)
                    if mime.hasUrls():
                        is_cut = False
                        if mime.hasFormat("application/x-kde-cutselection"):
                            is_cut = bytes(mime.data("application/x-kde-cutselection")).strip() == b"1"
                        paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
                        if paths:
                            return ClipboardPayload(paths=paths, is_cut=is_cut)
        except Exception:
            pass
        if self._memory_payload is not None:
            return ClipboardPayload(paths=list(self._memory_payload.paths), is_cut=self._memory_payload.is_cut)
        return ClipboardPayload(paths=[], is_cut=False)

    def has_paths(self) -> bool:
        return len(self.get_paths().paths) > 0

    def clear_cut_state(self) -> None:
        if self._memory_payload is not None:
            self._memory_payload.is_cut = False
