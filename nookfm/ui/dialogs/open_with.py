"""Open With: pick the program for a file, with icons, search and a default.

The list puts programs that declare the file's own type first, marks the
current default, and can remember the choice for that type so the next file of
the same kind opens without asking.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.filesystem import app_icons


def _takes_files(app) -> bool:
    """Programs that can open a file: they declare a type or carry a %f/%u placeholder."""
    if getattr(app, "mime_types", ()):
        return True
    cmd = str(getattr(app, "exec_cmd", "") or "")
    return any(token in cmd for token in ("%f", "%F", "%u", "%U"))


def app_icon(name: str, desktop_file: Path | None = None) -> QIcon:
    """The program's real icon, from its .desktop entry or the icon theme."""
    if desktop_file is not None:
        cached = app_icons.desktop_icon(desktop_file)
        if cached is not None:
            icon = QIcon(str(cached))
            if not icon.isNull():
                return icon
    if name:
        found = app_icons.find_theme_icon(name)
        if found is not None:
            icon = QIcon(str(found))
            if not icon.isNull():
                return icon
        themed = QIcon.fromTheme(name)
        if not themed.isNull():
            return themed
    return QIcon.fromTheme("application-x-executable")


class OpenWithDialog(QDialog):
    """Choose an application, optionally remember it for this file type."""

    def __init__(
        self,
        parent: QWidget | None,
        apps: list,
        *,
        mime: str = "",
        default_id: str = "",
        targets: list[Path] | None = None,
        remember: bool = False,
        custom_commands: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Open With")
        self.resize(560, 520)
        self._default_id = default_id
        self._all_apps = list(apps)
        self._custom_commands = [c for c in (custom_commands or []) if c.strip()]
        self._apps = self._visible_apps(False)
        self._default_id = default_id
        self._mime = mime
        self._remember_default = remember
        self.chosen = None
        self.set_as_default = False
        self.remember_for_type = False

        targets = targets or []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title = QLabel("Open with")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        if len(targets) == 1:
            sub = f"{targets[0].name}   ·   {mime or 'unknown type'}"
        elif targets:
            sub = f"{len(targets)} files   ·   {mime or 'unknown type'}"
        else:
            sub = mime or "unknown type"
        subtitle = QLabel(sub)
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search programs")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.setObjectName("OpenWithList")
        self.list.setIconSize(QSize(28, 28))
        self.list.setAlternatingRowColors(True)
        self.list.itemActivated.connect(lambda _item: self._accept_current())
        self.list.currentItemChanged.connect(self._on_current_changed)
        layout.addWidget(self.list, 1)

        self.show_all_box = QCheckBox("Show all programs")
        self.show_all_box.setToolTip("Also list programs that do not declare this file type, and hidden ones such as imv")
        self.show_all_box.toggled.connect(self._toggle_show_all)
        layout.addWidget(self.show_all_box)

        custom_row = QHBoxLayout()
        self.custom_edit = QLineEdit()
        self.custom_edit.setPlaceholderText("Custom command, for example: imv-dir %f   (the file is added when there is no %f)")
        self.custom_edit.returnPressed.connect(self._accept_custom)
        custom_row.addWidget(self.custom_edit, 1)
        self.custom_btn = QPushButton("Use command")
        self.custom_btn.clicked.connect(self._accept_custom)
        custom_row.addWidget(self.custom_btn)
        layout.addLayout(custom_row)

        self.remember_box = QCheckBox("Remember this choice for files of this type")
        self.remember_box.setChecked(bool(remember))
        layout.addWidget(self.remember_box)

        row = QHBoxLayout()
        self.default_btn = QPushButton("Set as default for this type")
        self.default_btn.setToolTip("Register this program as the default for this file type in your desktop")
        self.default_btn.clicked.connect(self._set_default)
        row.addWidget(self.default_btn)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept_current)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        layout.addLayout(row)

        self._populate()
        self.search.setFocus()

    # ---- list ------------------------------------------------------
    def _visible_apps(self, show_all: bool) -> list:
        if show_all:
            return list(self._all_apps)
        picked = [a for a in self._all_apps if _takes_files(a) or a.desktop_id == self._default_id]
        return picked or list(self._all_apps)

    def _toggle_show_all(self, checked: bool) -> None:
        self._apps = self._visible_apps(checked)
        self._populate()
        self._filter(self.search.text())

    def _accept_custom(self) -> None:
        cmd = self.custom_edit.text().strip()
        if not cmd:
            return
        from nookfm.filesystem.mime import custom_app

        self.chosen = custom_app(cmd)
        self.remember_for_type = self.remember_box.isChecked()
        self.accept()

    def _populate(self) -> None:
        self.list.clear()
        from nookfm.filesystem.mime import custom_app

        for cmd in self._custom_commands:
            item = QListWidgetItem(cmd)
            item.setIcon(QIcon.fromTheme("utilities-terminal"))
            item.setToolTip("Saved custom command")
            item.setData(Qt.ItemDataRole.UserRole, custom_app(cmd))
            self.list.addItem(item)
        preferred = [a for a in self._apps if self._mime and self._mime in getattr(a, "mime_types", ())]
        others = [a for a in self._apps if a not in preferred]
        for app in preferred + others:
            item = QListWidgetItem(app.name)
            item.setIcon(app_icon(getattr(app, "icon", ""), getattr(app, "desktop_file", None)))
            tags = []
            if getattr(app, "desktop_id", "") == self._default_id:
                tags.append("default")
            if app in preferred:
                tags.append("recommended")
            if getattr(app, "hidden", False):
                tags.append("hidden entry")
            if tags:
                item.setText(f"{app.name}    [{', '.join(tags)}]")
            item.setToolTip(f"{app.exec_cmd}\n{getattr(app, 'desktop_id', '')}")
            item.setData(Qt.ItemDataRole.UserRole, app)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        shown = 0
        for row in range(self.list.count()):
            item = self.list.item(row)
            visible = not needle or needle in item.text().lower()
            item.setHidden(not visible)
            shown += 1 if visible else 0
        if shown:
            for row in range(self.list.count()):
                if not self.list.item(row).isHidden():
                    self.list.setCurrentRow(row)
                    break

    def _on_current_changed(self, current, _previous) -> None:
        app = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        self.default_btn.setEnabled(app is not None and bool(self._mime))

    def _set_default(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.set_as_default = True
        self.chosen = item.data(Qt.ItemDataRole.UserRole)
        self.remember_for_type = True
        self.accept()

    def _accept_current(self) -> None:
        item = self.list.currentItem()
        if item is None or item.isHidden():
            for row in range(self.list.count()):
                if not self.list.item(row).isHidden():
                    item = self.list.item(row)
                    break
        if item is None:
            return
        self.chosen = item.data(Qt.ItemDataRole.UserRole)
        self.remember_for_type = self.remember_box.isChecked()
        self.accept()
