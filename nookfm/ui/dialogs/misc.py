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
    QGridLayout,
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
from nookfm.filesystem.browser import FileEntry, format_size, human_modified
from nookfm.filesystem.operations import ConflictAction
from nookfm.ui.dnd import extract_local_paths_from_mime
from nookfm.ui.media_player import SideViewMediaPlayer
from nookfm.ui.qt_safety import clear_focus_safely, mark_destroyed


class ConflictDialog(QDialog):
    """Ask what to do when a name clashes: Replace, Skip, Keep both, or Cancel."""

    def __init__(self, src: Path, dst: Path, parent: QWidget | None = None, remaining: int = 0) -> None:
        super().__init__(parent)
        self.setWindowTitle("Item already exists")
        self.action = ConflictAction.CANCEL
        self.apply_to_all = False

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        heading = QLabel(f"<b>{dst.name}</b> already exists in <b>{dst.parent.name or dst.parent}</b>.")
        heading.setWordWrap(True)
        lay.addWidget(heading)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        grid.addWidget(QLabel(""), 0, 0)
        grid.addWidget(QLabel("<b>Existing</b>"), 0, 1)
        grid.addWidget(QLabel("<b>Incoming</b>"), 0, 2)
        grid.addWidget(QLabel("Size"), 1, 0)
        grid.addWidget(QLabel(_describe_size(dst)), 1, 1)
        grid.addWidget(QLabel(_describe_size(src)), 1, 2)
        grid.addWidget(QLabel("Modified"), 2, 0)
        grid.addWidget(QLabel(_describe_modified(dst)), 2, 1)
        grid.addWidget(QLabel(_describe_modified(src)), 2, 2)
        lay.addLayout(grid)

        self._all_cb = QCheckBox(
            f"Do this for all {remaining} remaining conflicts" if remaining > 0
            else "Do this for all remaining conflicts"
        )
        lay.addWidget(self._all_cb)

        btns = QHBoxLayout()
        btns.addStretch(1)
        for label, act, primary in (
            ("Replace", ConflictAction.REPLACE, True),
            ("Skip", ConflictAction.SKIP, False),
            ("Keep both", ConflictAction.RENAME, False),
            ("Cancel", ConflictAction.CANCEL, False),
        ):
            b = QPushButton(label)
            b.setObjectName("PrimaryButton" if primary else "GhostButton")
            b.setDefault(primary)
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


def _describe_size(path: Path) -> str:
    try:
        if path.is_dir():
            return "folder"
        return format_size(path.stat().st_size)
    except OSError:
        return "unknown"


def _describe_modified(path: Path) -> str:
    try:
        return human_modified(path.stat().st_mtime)
    except OSError:
        return "unknown"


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
            quick_autoplay = bool(
                self._core.config.get("media.quick_look_autoplay", False)
                or self._core.config.get("media.autoplay", False)
            )
            player.apply_prefs(
                autoplay=quick_autoplay,
                video_engine=str(self._core.config.get("media.preview_video_engine", "ffmpeg")),
                preview_fps=int(self._core.config.get("media.preview_fps", 20) or 20),
                preview_width=int(self._core.config.get("media.preview_width", 640) or 640),
                hwdecode=bool(self._core.config.get("media.preview_hwdecode", True)),
                preview_mpv=False,  # Space preview never uses mpv: ffmpeg stills, Qt for playback
                mpv_cap=bool(self._core.config.get("media.mpv_session_cap", True)),
                loop=bool(self._core.config.get("media.loop", False)),
                volume=int(self._core.config.get("media.volume", 75) or 0),
                muted=bool(self._core.config.get("media.muted", False)),
                backend=str(self._core.config.get("media.video_backend", "auto") or "auto"),
                subtitles=bool(self._core.config.get("media.subtitles_auto", True)),
                play_siblings=bool(self._core.config.get("media.play_siblings", True)),
                speed=float(self._core.config.get("media.default_speed", 1.0) or 1.0),
            )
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
            player.setFocus()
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
