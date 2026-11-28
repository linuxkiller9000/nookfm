"""The repository list: every repo by name, and clone from a URL."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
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

from nookfm.git.repos import (
    RepoEntry,
    clone,
    clone_dir,
    describe,
    discover,
    forget,
    known_roots,
    remember,
)


class RepoListDialog(QDialog):
    """Repositories by name, with a clone row at the bottom."""

    def __init__(self, core, start_dir: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._start = Path(start_dir)
        self.opened_path: Optional[Path] = None
        self.setWindowTitle("Repositories")
        self.resize(720, 520)

        lay = QVBoxLayout(self)
        head = QLabel("Repositories")
        head.setStyleSheet("font-weight:700; font-size:11pt;")
        lay.addWidget(head)
        self._hint = QLabel("")
        self._hint.setObjectName("MutedLabel")
        self._hint.setWordWrap(True)
        lay.addWidget(self._hint)

        row = QHBoxLayout()
        self._scope = QComboBox()
        self._scope.addItem("This folder", "start")
        self._scope.addItem("Home", "home")
        self._scope.addItem("Saved repositories", "saved")
        self._scope.currentIndexChanged.connect(lambda _i: self.reload())
        self._refresh = QPushButton("Refresh")
        self._refresh.setObjectName("GhostButton")
        self._refresh.clicked.connect(self.reload)
        row.addWidget(QLabel("Show:"))
        row.addWidget(self._scope)
        row.addStretch(1)
        row.addWidget(self._refresh)
        lay.addLayout(row)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(lambda _i: self.open_selected())
        lay.addWidget(self._list, 1)

        buttons = QHBoxLayout()
        self._open_btn = QPushButton("Open in NookFM")
        self._open_btn.setObjectName("PrimaryButton")
        self._open_btn.clicked.connect(self.open_selected)
        self._manager_btn = QPushButton("Git manager")
        self._manager_btn.setObjectName("GhostButton")
        self._manager_btn.clicked.connect(self.open_manager)
        self._forget_btn = QPushButton("Remove from list")
        self._forget_btn.setObjectName("GhostButton")
        self._forget_btn.clicked.connect(self.forget_selected)
        buttons.addWidget(self._open_btn)
        buttons.addWidget(self._manager_btn)
        buttons.addWidget(self._forget_btn)
        buttons.addStretch(1)
        close = QPushButton("Close")
        close.setObjectName("GhostButton")
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        lay.addLayout(buttons)

        lay.addWidget(QLabel("Clone a repository"))
        clone_row = QHBoxLayout()
        self._url = QLineEdit()
        self._url.setPlaceholderText("git@github.com:user/repo.git  or  https://host/user/repo.git")
        self._dest = QLineEdit(str(clone_dir(self._core.config)))
        self._clone_btn = QPushButton("Clone")
        self._clone_btn.setObjectName("PrimaryButton")
        self._clone_btn.clicked.connect(self.do_clone)
        clone_row.addWidget(self._url, 2)
        clone_row.addWidget(self._dest, 1)
        clone_row.addWidget(self._clone_btn)
        lay.addLayout(clone_row)

        self._status = QLabel("")
        self._status.setObjectName("MutedLabel")
        self._status.setWordWrap(True)
        lay.addWidget(self._status)

        self.reload()

    # ---- helpers ----------------------------------------------------------
    def _say(self, text: str, error: bool = False) -> None:
        self._status.setText(text)
        self._status.setStyleSheet("color:#f87171;" if error else "color:#4ade80;")

    def entries(self) -> list[RepoEntry]:
        scope = str(self._scope.currentData())
        if scope == "saved":
            dirs = known_roots(self._core.config)
            return [e for e in (describe(d) for d in dirs) if e is not None]
        if scope == "home":
            return discover([Path.home()])
        return discover([self._start], depth=2)

    def reload(self) -> None:
        self._list.clear()
        entries = self.entries()
        for entry in entries:
            item = QListWidgetItem(entry.line)
            item.setData(Qt.ItemDataRole.UserRole, str(entry.root))
            item.setToolTip(str(entry.root))
            self._list.addItem(item)
        self._hint.setText(
            f"{len(entries)} repositor{'y' if len(entries) == 1 else 'ies'} · "
            f"double-click to open one, or clone from a URL below. Cloning uses your existing ssh keys."
        )

    def _selected(self) -> Optional[Path]:
        item = self._list.currentItem()
        if item is None:
            return None
        return Path(str(item.data(Qt.ItemDataRole.UserRole)))

    # ---- actions ----------------------------------------------------------
    def open_selected(self) -> None:
        path = self._selected()
        if path is None:
            self._say("Pick a repository first", error=True)
            return
        remember(self._core.config, path)
        self.opened_path = path
        self.accept()

    def open_manager(self) -> None:
        path = self._selected()
        if path is None:
            self._say("Pick a repository first", error=True)
            return
        from nookfm.ui.dialogs.git_manager import GitManagerDialog

        remember(self._core.config, path)
        GitManagerDialog(self._core, path, self).exec()
        self.reload()

    def forget_selected(self) -> None:
        path = self._selected()
        if path is None:
            self._say("Pick a repository first", error=True)
            return
        forget(self._core.config, path)
        self.reload()
        self._say("Removed from the list")

    def do_clone(self) -> None:
        url = self._url.text().strip()
        dest = Path(self._dest.text().strip() or str(clone_dir(self._core.config)))
        result = clone(url, dest)
        if not result.ok:
            self._say(result.message, error=True)
            return
        target = Path(result.output or dest)
        remember(self._core.config, target)
        self._url.clear()
        self.reload()
        self._say(f"Cloned into {target}")
        self.opened_path = target
