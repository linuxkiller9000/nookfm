"""Side-by-side result of comparing two files, using the same colours as the git diff view."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QTextBrowser, QVBoxLayout

from nookfm.filesystem.compare import compare_files
from nookfm.ui.dialogs.diff import diff_to_html


class CompareDialog(QDialog):
    def __init__(self, a: Path, b: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Compare {Path(a).name} and {Path(b).name}")
        self.resize(860, 620)
        result = compare_files(a, b)
        self.result = result
        lay = QVBoxLayout(self)
        if result.kind == "text":
            summary = f"{result.added} lines added, {result.removed} removed (second file compared with the first)"
        else:
            summary = result.message
        self._summary = QLabel(summary)
        lay.addWidget(self._summary)
        self._view = QTextBrowser()
        if result.kind == "text":
            self._view.setHtml(diff_to_html(result.diff))
        lay.addWidget(self._view, 1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        lay.addWidget(close)
