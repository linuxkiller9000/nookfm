"""Utility dialogs: Conflict resolution, Batch Rename, New Launcher, and Quick Preview."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry, format_size
from nookfm.filesystem.operations import ConflictAction
from nookfm.ui.dnd import extract_local_paths_from_mime
from nookfm.ui.media_player import SideViewMediaPlayer
from nookfm.ui.qt_safety import clear_focus_safely, mark_destroyed


class ConflictDialog(QDialog):
    """Interactive copy/move conflict prompt (Skip / Replace / Rename / Cancel)."""

    def __init__(self, src: Path, dst: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("File Conflict")
        self.action = ConflictAction.CANCEL
        self.apply_to_all = False

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Destination already exists:\n{dst}"))
        lay.addWidget(QLabel(f"Source: {src}"))

        self._all_cb = QCheckBox("Apply choice to remaining conflicts in this operation")
        lay.addWidget(self._all_cb)

        btns = QHBoxLayout()
        for label, act in (
            ("Skip", ConflictAction.SKIP),
            ("Rename", ConflictAction.RENAME),
            ("Replace", ConflictAction.REPLACE),
            ("Cancel", ConflictAction.CANCEL),
        ):
            b = QPushButton(label)
            if act == ConflictAction.RENAME:
                b.setObjectName("PrimaryButton")
            b.clicked.connect(lambda _=False, a=act: self._choose(a))
            btns.addWidget(b)
        lay.addLayout(btns)

    def _choose(self, act: ConflictAction) -> None:
        self.action = act
        self.apply_to_all = self._all_cb.isChecked()
        self.accept()

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)


class BatchRenameDialog(QDialog):
    """Multi-file batch rename dialog with find/replace, prefix/suffix, and numbering."""

    def __init__(self, entries: list[FileEntry], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Batch Rename ({len(entries)} items)")
        self._entries = entries
        self.resize(460, 340)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.find_edit = QLineEdit()
        self.replace_edit = QLineEdit()
        self.prefix_edit = QLineEdit()
        self.suffix_edit = QLineEdit()
        self.num_cb = QCheckBox("Append sequence number (_001, _002...)")
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 99999)
        self.start_spin.setValue(1)

        form.addRow("Find text:", self.find_edit)
        form.addRow("Replace with:", self.replace_edit)
        form.addRow("Prefix:", self.prefix_edit)
        form.addRow("Suffix:", self.suffix_edit)
        form.addRow("", self.num_cb)
        form.addRow("Start number:", self.start_spin)
        lay.addLayout(form)

        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        lay.addWidget(QLabel("Preview:"))
        lay.addWidget(self._preview, 1)

        for w in (self.find_edit, self.replace_edit, self.prefix_edit, self.suffix_edit):
            w.textChanged.connect(self._update_preview)
        self.num_cb.toggled.connect(self._update_preview)
        self.start_spin.valueChanged.connect(self._update_preview)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._update_preview()

    def _update_preview(self) -> None:
        lines = []
        find_t = self.find_edit.text()
        rep_t = self.replace_edit.text()
        pre = self.prefix_edit.text()
        suf = self.suffix_edit.text()
        num = self.num_cb.isChecked()
        for idx, e in enumerate(self._entries[:25], start=self.start_spin.value()):
            stem = e.path.stem
            ext = e.path.suffix
            if find_t:
                stem = stem.replace(find_t, rep_t)
            new_stem = f"{pre}{stem}{suf}"
            if num:
                new_stem = f"{new_stem}_{idx:03d}"
            lines.append(f"{e.name}  ->  {new_stem}{ext}")
        self._preview.setPlainText("\n".join(lines))

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)


class NewLauncherDialog(QDialog):
    """Creates an XDG .desktop application launcher in the current directory."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Create Desktop Launcher")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.exec_edit = QLineEdit()
        self.comment_edit = QLineEdit()
        self.terminal_cb = QCheckBox("Run inside terminal")
        form.addRow("Name:", self.name_edit)
        form.addRow("Command:", self.exec_edit)
        form.addRow("Comment:", self.comment_edit)
        form.addRow("", self.terminal_cb)
        lay.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)


class QuickPreviewDialog(QDialog):
    """Spacebar quick preview modal powered by side-view ffmpeg thumbnails & drop-to-preview."""

    def __init__(self, core: NookCoreApp, entry: FileEntry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._player: SideViewMediaPlayer | None = None
        self.setAcceptDrops(True)
        self.resize(620, 460)

        outer = QVBoxLayout(self)
        self._head = QLabel("")
        self._head.setStyleSheet("font-weight: 600;")
        outer.addWidget(self._head)

        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._body, 1)

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        outer.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

        self.load_entry(entry)

    def load_entry(self, entry: FileEntry) -> None:
        if self._player is not None:
            self._player.stop_and_release(release_audio=True)
            self._player = None
        while self._body_lay.count():
            it = self._body_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        self.setWindowTitle(f"Preview — {entry.name}")
        data = self._core.previews.build_preview(entry, generate_thumb=True)
        self._head.setText(f"{data.title}  ·  {data.subtitle}")

        if data.kind in ("audio", "video"):
            player = SideViewMediaPlayer(compact=False, parent=self)
            player.load_media(
                data.path,
                is_video=(data.kind == "video"),
                duration_sec=data.duration_seconds,
                initial_thumb=data.thumbnail_path,
                thumbnails=self._core.thumbnails,
            )
            player.media_dropped.connect(self._on_media_dropped)
            self._player = player
            self._body_lay.addWidget(player, 1 if data.kind == "video" else 0)
            if data.kind == "audio" and data.metadata:
                info = "\n".join(f"{k}: {v}" for k, v in data.metadata.items())
                ed = QPlainTextEdit()
                ed.setReadOnly(True)
                ed.setPlainText(info)
                self._body_lay.addWidget(ed, 1)
        elif data.thumbnail_path and data.thumbnail_path.is_file():
            lbl = QLabel()
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pix = QPixmap(str(data.thumbnail_path))
            if not pix.isNull():
                lbl.setPixmap(pix.scaled(560, 340, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            self._body_lay.addWidget(lbl, 1)
        elif data.text_preview:
            ed = QPlainTextEdit()
            ed.setReadOnly(True)
            ed.setPlainText(data.text_preview)
            self._body_lay.addWidget(ed, 1)
        elif data.archive_members:
            ed = QPlainTextEdit()
            ed.setReadOnly(True)
            ed.setPlainText("\n".join(f"{m.name} ({format_size(m.size)})" for m in data.archive_members))
            self._body_lay.addWidget(ed, 1)
        else:
            info = "\n".join(f"{k}: {v}" for k, v in data.metadata.items())
            ed = QPlainTextEdit()
            ed.setReadOnly(True)
            ed.setPlainText(info)
            self._body_lay.addWidget(ed, 1)

    def _on_media_dropped(self, path: Path) -> None:
        entry = self._core.browser.stat_entry(path)
        if entry is not None:
            self.load_entry(entry)

    def dragEnterEvent(self, event) -> None:
        if extract_local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event) -> None:
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            entry = self._core.browser.stat_entry(paths[0])
            if entry is not None:
                self.load_entry(entry)
                event.acceptProposedAction()
                return
        event.ignore()

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        if self._player is not None:
            self._player.stop_and_release(release_audio=True)
            self._player = None
        super().done(result)
