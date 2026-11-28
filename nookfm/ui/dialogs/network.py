"""Connect to a server: SFTP with the ssh keys already on the machine, or an SMB share."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nookfm.navigation.network import (
    NetworkLocation,
    forget_location,
    gio_available,
    mount,
    mount_root,
    parse_uri,
    saved_locations,
    save_location,
    sshfs_available,
    unmount,
)


class NetworkDialog(QDialog):
    """Add, connect and forget server locations."""

    def __init__(self, core, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self.opened_path: Optional[Path] = None
        self.setWindowTitle("Connect to Server")
        self.resize(620, 560)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "SFTP uses the ssh keys already on this machine, so a server that works in a terminal works here. "
            "SMB goes through gio."
        )
        intro.setObjectName("MutedLabel")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        self._saved = QListWidget()
        self._saved.setMaximumHeight(130)
        self._saved.itemDoubleClicked.connect(lambda _i: self.connect_saved())
        lay.addWidget(QLabel("Saved servers"))
        lay.addWidget(self._saved)

        saved_row = QHBoxLayout()
        self._connect_saved_btn = QPushButton("Connect to selected")
        self._connect_saved_btn.setObjectName("GhostButton")
        self._connect_saved_btn.clicked.connect(self.connect_saved)
        self._disconnect_btn = QPushButton("Disconnect")
        self._disconnect_btn.setObjectName("GhostButton")
        self._disconnect_btn.clicked.connect(self.disconnect_saved)
        self._forget_btn = QPushButton("Forget")
        self._forget_btn.setObjectName("GhostButton")
        self._forget_btn.clicked.connect(self.forget_saved)
        saved_row.addWidget(self._connect_saved_btn)
        saved_row.addWidget(self._disconnect_btn)
        saved_row.addWidget(self._forget_btn)
        saved_row.addStretch(1)
        lay.addLayout(saved_row)

        form = QFormLayout()
        self._kind = QComboBox()
        self._kind.addItem("SFTP (ssh)", "sftp")
        self._kind.addItem("SMB / Windows share", "smb")
        self._kind.currentIndexChanged.connect(lambda _i: self._sync_fields())
        form.addRow("Type:", self._kind)

        self._uri = QLineEdit()
        self._uri.setPlaceholderText("sftp://user@host:22/folder  or  smb://user@host/share")
        self._uri.editingFinished.connect(self._fill_from_uri)
        form.addRow("Address:", self._uri)

        self._host = QLineEdit()
        form.addRow("Server:", self._host)
        self._user = QLineEdit()
        form.addRow("User:", self._user)
        self._port = QSpinBox()
        self._port.setRange(0, 65535)
        self._port.setSpecialValueText("default")
        form.addRow("Port:", self._port)
        self._path = QLineEdit()
        self._path.setPlaceholderText("remote folder, or share name for SMB")
        form.addRow("Folder:", self._path)
        self._label = QLineEdit()
        self._label.setPlaceholderText("name in the list (optional)")
        form.addRow("Name:", self._label)

        self._remember = QCheckBox("Remember this server")
        self._remember.setChecked(True)
        form.addRow("", self._remember)
        lay.addLayout(form)

        self._status = QLabel("")
        self._status.setObjectName("MutedLabel")
        self._status.setWordWrap(True)
        lay.addWidget(self._status)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._connect_btn = QPushButton("Connect")
        self._connect_btn.setObjectName("PrimaryButton")
        self._connect_btn.clicked.connect(self.connect_new)
        cancel = QPushButton("Close")
        cancel.setObjectName("GhostButton")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addWidget(self._connect_btn)
        lay.addLayout(buttons)

        self._reload_saved()
        self._sync_fields()

    # ---- helpers ----------------------------------------------------------
    def _sync_fields(self) -> None:
        is_smb = self._kind.currentData() == "smb"
        self._port.setEnabled(not is_smb)
        self._path.setPlaceholderText("share name" if is_smb else "remote folder")

    def _fill_from_uri(self) -> None:
        loc = parse_uri(self._uri.text())
        if loc is None:
            return
        self._kind.setCurrentIndex(max(0, self._kind.findData(loc.kind)))
        self._host.setText(loc.host)
        self._user.setText(loc.user)
        self._port.setValue(loc.port)
        self._path.setText(loc.path)

    def location(self) -> Optional[NetworkLocation]:
        host = self._host.text().strip()
        if not host:
            return None
        return NetworkLocation(
            kind=str(self._kind.currentData() or "sftp"),
            host=host,
            user=self._user.text().strip(),
            port=int(self._port.value()),
            path=self._path.text().strip().strip("/"),
            label=self._label.text().strip(),
        )

    def _say(self, text: str, error: bool = False) -> None:
        self._status.setText(text)
        self._status.setStyleSheet("color:#f87171;" if error else "color:#4ade80;")

    def _reload_saved(self) -> None:
        self._saved.clear()
        for loc in saved_locations(self._core.config):
            item = QListWidgetItem(loc.display)
            item.setData(0x0100, loc.uri)  # Qt.UserRole
            self._saved.addItem(item)
        self._saved.setEnabled(self._saved.count() > 0)

    def _selected_saved(self) -> Optional[NetworkLocation]:
        item = self._saved.currentItem()
        if item is None:
            return None
        return parse_uri(str(item.data(0x0100)))

    def _tools_note(self) -> str:
        missing = []
        if not sshfs_available():
            missing.append("sshfs (SFTP)")
        if not gio_available():
            missing.append("gio (SMB)")
        if not missing:
            return ""
        return "Not installed here: " + ", ".join(missing) + "."

    # ---- actions ----------------------------------------------------------
    def connect_new(self) -> None:
        loc = self.location()
        if loc is None:
            self._say("Enter a server name first", error=True)
            return
        result = mount(loc, mount_root(self._core.config), config=self._core.config)
        if not result.ok:
            self._say(result.message + (" " + self._tools_note() if self._tools_note() else ""), error=True)
            return
        if self._remember.isChecked():
            save_location(self._core.config, loc)
            self._reload_saved()
        self.opened_path = result.mount_path
        self._say(result.message)
        self.accept()

    def connect_saved(self) -> None:
        loc = self._selected_saved()
        if loc is None:
            self._say("Pick a saved server first", error=True)
            return
        result = mount(loc, mount_root(self._core.config), config=self._core.config)
        if not result.ok:
            self._say(result.message, error=True)
            return
        self.opened_path = result.mount_path
        self._say(result.message)
        self.accept()

    def disconnect_saved(self) -> None:
        loc = self._selected_saved()
        if loc is None:
            self._say("Pick a saved server first", error=True)
            return
        result = unmount(loc, mount_root(self._core.config))
        self._say(result.message, error=not result.ok)

    def forget_saved(self) -> None:
        loc = self._selected_saved()
        if loc is None:
            self._say("Pick a saved server first", error=True)
            return
        forget_location(self._core.config, loc)
        self._reload_saved()
        self._say(f"Forgot {loc.display}")
