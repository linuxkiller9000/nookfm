"""Disk usage dialog: what is taking the space in a folder, biggest first, with bars."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from nookfm.filesystem.diskusage import UsageItem, scan_folder
from nookfm.ui.dialogs.duplicates import human_size
from nookfm.ui.qt_safety import is_qt_valid, safe_emit


def bar_text(fraction: float, width: int = 14) -> str:
    n = max(0, min(width, round(fraction * width)))
    return "\u2588" * n + "\u2591" * (width - n)


class DiskUsageDialog(QDialog):
    _finished = Signal(object)

    def __init__(self, root: Path, open_path: Callable[[Path], None], trash: Callable[[list[Path]], None], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Disk Usage: {root.name or str(root)}")
        self.resize(760, 480)
        self._root = Path(root)
        self._open = open_path
        self._trash = trash
        self._cancel = threading.Event()
        lay = QVBoxLayout(self)
        self._status = QLabel("Measuring...")
        lay.addWidget(self._status)
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["Name", "Size", "Share", "Files"])
        self._tree.setRootIsDecorated(False)
        self._tree.setColumnWidth(0, 260)
        self._tree.setColumnWidth(2, 250)
        self._tree.itemDoubleClicked.connect(self._on_open)
        lay.addWidget(self._tree, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self._btn_trash = QPushButton("Move Selected to Trash")
        self._btn_trash.clicked.connect(self._trash_selected)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        row.addWidget(self._btn_trash)
        row.addWidget(btn_close)
        lay.addLayout(row)
        self._finished.connect(self._on_finished)
        self.finished.connect(lambda *_: self._cancel.set())
        cancel = self._cancel

        def work() -> None:
            items = scan_folder(self._root, cancel=cancel.is_set)
            if not cancel.is_set():
                safe_emit(self, self._finished, items)

        threading.Thread(target=work, name="nookfm-diskusage", daemon=True).start()

    def _on_finished(self, items: list) -> None:
        if not is_qt_valid(self):
            return
        total = sum(i.size for i in items)
        self._tree.clear()
        for i in items:
            frac = (i.size / total) if total else 0.0
            name = i.path.name + ("/" if i.is_dir else "")
            it = QTreeWidgetItem([name, human_size(i.size), f"{bar_text(frac)} {frac * 100:.0f}%", str(i.files) if i.is_dir else ""])
            it.setData(0, Qt.ItemDataRole.UserRole, str(i.path))
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight)
            if i.is_dir:
                it.setForeground(0, QColor("#8fb4ff"))
            self._tree.addTopLevelItem(it)
        self._status.setText(f"{len(items)} items, {human_size(total)} in total")

    def _selected_paths(self) -> list[Path]:
        return [Path(str(it.data(0, Qt.ItemDataRole.UserRole))) for it in self._tree.selectedItems()]

    def _on_open(self, item, _col) -> None:
        p = Path(str(item.data(0, Qt.ItemDataRole.UserRole)))
        if p.is_dir():
            self._open(p)
            self.close()

    def _trash_selected(self) -> None:
        paths = self._selected_paths()
        if not paths:
            return
        self._trash(paths)
        for it in self._tree.selectedItems():
            self._tree.takeTopLevelItem(self._tree.indexOfTopLevelItem(it))
