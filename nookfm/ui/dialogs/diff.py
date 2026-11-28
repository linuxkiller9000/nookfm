"""A readable view of what changed inside one file, straight from git diff."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from nookfm.git.status import GitStatusService, git_available, read_status


def diff_to_html(text: str) -> str:
    """Colour a unified diff the way a person expects: green adds, red removes."""
    rows: list[str] = []
    for line in text.splitlines():
        safe = html.escape(line) or "&nbsp;"
        if line.startswith("+++") or line.startswith("---"):
            rows.append(f'<div style="color:#94a3b8;">{safe}</div>')
        elif line.startswith("@@"):
            rows.append(f'<div style="color:#7dd3fc;">{safe}</div>')
        elif line.startswith("+"):
            rows.append(f'<div style="color:#4ade80;">{safe}</div>')
        elif line.startswith("-"):
            rows.append(f'<div style="color:#f87171;">{safe}</div>')
        else:
            rows.append(f'<div style="color:#cbd5e1;">{safe}</div>')
    return '<div style="font-family:monospace; white-space:pre; font-size:10pt;">' + "".join(rows) + "</div>"


class _DiffBridge(QObject):
    ready = Signal(str)


class DiffDialog(QDialog):
    """Shows the git diff for one file without blocking the window."""

    def __init__(self, core, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._path = Path(path)
        self.setWindowTitle(f"Changes in {self._path.name}")
        self.resize(860, 620)

        lay = QVBoxLayout(self)
        header = QLabel(f"<b>{self._path.name}</b>")
        lay.addWidget(header)
        self._subtitle = QLabel("")
        self._subtitle.setObjectName("SecondaryLabel")
        lay.addWidget(self._subtitle)

        self._view = QTextBrowser()
        self._view.setOpenExternalLinks(False)
        lay.addWidget(self._view, 1)

        self._close_btn = QPushButton("Close")
        self._close_btn.setObjectName("GhostButton")
        self._close_btn.clicked.connect(self.accept)
        lay.addWidget(self._close_btn)

        self._bridge = _DiffBridge(self)
        self._bridge.ready.connect(self._show)
        self._view.setHtml("<div style='color:#94a3b8;'>Reading git diff...</div>")
        self._load()

    def _load(self) -> None:
        status = read_status(self._path.parent)
        entry = status.for_path(self._path) if status.is_repo else None
        if not git_available():
            self._show("git is not installed, so there is no diff to show.")
            return
        if not status.is_repo:
            self._show(f"{self._path.parent} is not inside a git repository.")
            return
        label = entry.label if entry is not None else "unchanged"
        staged = bool(getattr(entry, "staged", False))
        self._subtitle.setText(f"{status.branch or 'repository'} · {label}" + (" · staged" if staged else ""))
        service = GitStatusService()
        service.diff_async(status.root, self._path, staged).add_done_callback(
            lambda fut: self._bridge.ready.emit(str(fut.result()) if not fut.exception() else str(fut.exception()))
        )

    def _show(self, text: str) -> None:
        if not text.strip():
            text = "No changes in this file."
        self._view.setHtml(diff_to_html(text))

    def html(self) -> str:
        return self._view.toHtml()
