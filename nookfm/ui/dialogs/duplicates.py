"""Duplicate finder: scan a folder on a worker thread, tick the extra copies, send them to Trash."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from nookfm.filesystem.duplicates import DuplicateGroup, find_duplicates
from nookfm.ui.qt_safety import is_qt_valid, safe_emit


def human_size(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n} B"


def default_keep(paths: list[Path]) -> Path:
    """Keep the oldest copy (the original); the rest are ticked for removal."""
    def key(p: Path) -> tuple[float, str]:
        try:
            return (p.stat().st_mtime, str(p))
        except OSError:
            return (float("inf"), str(p))

    return min(paths, key=key)


class DuplicatesDialog(QDialog):
    _finished = Signal(object)
    _progress = Signal(str)

    def __init__(self, root: Path, trash: Callable[[list[Path]], None], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Duplicate Files in {root.name or str(root)}")
        self.resize(760, 520)
        self._root = Path(root)
        self._trash = trash
        self._cancel = threading.Event()
        self._groups: list[DuplicateGroup] = []

        lay = QVBoxLayout(self)
        self._status = QLabel("Scanning...")
        lay.addWidget(self._status)
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["File", "Size", "Folder"])
        self._tree.setColumnWidth(0, 280)
        self._tree.setRootIsDecorated(True)
        lay.addWidget(self._tree, 1)

        row = QHBoxLayout()
        self._cb_sub = QCheckBox("Include subfolders")
        self._cb_sub.setChecked(True)
        self._cb_sub.toggled.connect(self.start)
        row.addWidget(self._cb_sub)
        row.addStretch(1)
        self._btn_trash = QPushButton("Move Ticked to Trash")
        self._btn_trash.setEnabled(False)
        self._btn_trash.clicked.connect(self._trash_ticked)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        row.addWidget(self._btn_trash)
        row.addWidget(btn_close)
        lay.addLayout(row)

        self._finished.connect(self._on_finished)
        self._progress.connect(self._status.setText)
        self.start()

    # ---- scanning -------------------------------------------------
    def start(self, *_args) -> None:
        self._cancel.set()
        self._cancel = threading.Event()
        cancel = self._cancel
        recursive = self._cb_sub.isChecked()
        self._tree.clear()
        self._btn_trash.setEnabled(False)
        self._status.setText("Scanning...")

        def work() -> None:
            groups = find_duplicates(
                self._root,
                recursive=recursive,
                cancel=cancel.is_set,
                progress=lambda m: safe_emit(self, self._progress, m) if not cancel.is_set() else None,
            )
            if not cancel.is_set():
                safe_emit(self, self._finished, groups)

        threading.Thread(target=work, name="nookfm-duplicates", daemon=True).start()

    def _on_finished(self, groups: list) -> None:
        if not is_qt_valid(self):
            return
        self._groups = list(groups)
        self._tree.clear()
        for g in self._groups:
            keep = default_keep(g.paths)
            top = QTreeWidgetItem([f"{len(g.paths)} identical files", human_size(g.size), f"frees {human_size(g.wasted)}"])
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self._tree.addTopLevelItem(top)
            for p in g.paths:
                child = QTreeWidgetItem([p.name, human_size(g.size), str(p.parent)])
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                child.setCheckState(0, Qt.CheckState.Unchecked if p == keep else Qt.CheckState.Checked)
                child.setData(0, Qt.ItemDataRole.UserRole, str(p))
                top.addChild(child)
            top.setExpanded(True)
        total = sum(g.wasted for g in self._groups)
        if self._groups:
            self._status.setText(
                f"{len(self._groups)} sets of identical files, {human_size(total)} could be freed. "
                "The oldest copy in each set is kept; tick the ones to remove."
            )
        else:
            self._status.setText("No duplicate files found.")
        self._btn_trash.setEnabled(bool(self._groups))

    # ---- acting ---------------------------------------------------
    def ticked_paths(self) -> list[Path]:
        out: list[Path] = []
        for i in range(self._tree.topLevelItemCount()):
            top = self._tree.topLevelItem(i)
            checked = [
                top.child(j) for j in range(top.childCount()) if top.child(j).checkState(0) == Qt.CheckState.Checked
            ]
            if len(checked) >= top.childCount():
                # Never remove every copy of a file: keep the first one of this set.
                checked = checked[1:]
            out.extend(Path(c.data(0, Qt.ItemDataRole.UserRole)) for c in checked)
        return out

    def _trash_ticked(self) -> None:
        paths = self.ticked_paths()
        if not paths:
            return
        self._trash(paths)
        self._status.setText(f"Moved {len(paths)} files to Trash. Run the scan again to refresh.")
        self._tree.clear()
        self._btn_trash.setEnabled(False)

    def closeEvent(self, event) -> None:
        self._cancel.set()
        super().closeEvent(event)
