"""Zoxide quick-jump command palette dialog."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed


class ZoxideQuickJumpDialog(QDialog):
    """Fuzzy directory jumper backed directly by zoxide's database."""

    directory_selected = Signal(Path)

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self.setWindowTitle("Zoxide Quick Jump")
        self.resize(520, 360)

        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        if not core.zoxide.is_available():
            lbl = QLabel(
                "zoxide is not installed on this system.\n\n"
                "Install on Arch Linux with:\n"
                "  sudo pacman -S zoxide"
            )
            lbl.setWordWrap(True)
            lay.addWidget(lbl)
            btn = QPushButton("Close")
            btn.clicked.connect(self.reject)
            lay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignRight)
            return

        top = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Type fuzzy folder keywords (ranked by frecency)...")
        self._input.textChanged.connect(self._refresh)
        self._input.returnPressed.connect(self._accept_selected)
        btn_refresh = QPushButton("↻")
        btn_refresh.setToolTip("Refresh zoxide entries")
        btn_refresh.clicked.connect(lambda: self._refresh(self._input.text()))
        top.addWidget(self._input, 1)
        top.addWidget(btn_refresh)
        lay.addLayout(top)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(lambda *_: self._accept_selected())
        lay.addWidget(self._list, 1)

        self._hint = QLabel("Enter to jump · Esc to cancel")
        self._hint.setObjectName("MutedLabel")
        lay.addWidget(self._hint)

        self._refresh("")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if hasattr(self, "_input"):
            QTimer.singleShot(0, self._focus_input)

    def _focus_input(self) -> None:
        if is_qt_valid(self) and hasattr(self, "_input") and is_qt_valid(self._input) and self.isVisible():
            self._input.setFocus()

    def _refresh(self, query: str) -> None:
        self._list.clear()
        entries = self._core.zoxide.list_entries(query)
        if not entries:
            item = QListWidgetItem("No matching zoxide directories")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(item)
            return
        for e in entries:
            item = QListWidgetItem(f"{e.score:6.1f}  ·  {e.path}")
            item.setData(Qt.ItemDataRole.UserRole, str(e.path))
            self._list.addItem(item)
        self._list.setCurrentRow(0)

    def _accept_selected(self) -> None:
        item = self._list.currentItem()
        if not item:
            return
        raw = item.data(Qt.ItemDataRole.UserRole)
        if raw:
            self.directory_selected.emit(Path(raw))
            self.accept()

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)
