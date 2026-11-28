"""File & folder Properties dialog with General, Permissions editor, and Checksums."""

from __future__ import annotations

import stat
import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry, format_size, format_timestamp
from nookfm.filesystem.permissions import apply_mode, read_permissions
from nookfm.tasks.manager import TaskContext
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit


class PropertiesDialog(QDialog):
    """Displays metadata, POSIX permissions editor, open-with info, and checksums."""

    _async_ready = Signal()

    def __init__(self, core: NookCoreApp, entry: FileEntry, initial_tab: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self._entry = entry
        self._pending_lock = threading.Lock()
        self.setWindowTitle(f"Properties — {entry.name}")
        self.resize(470, 440)

        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # --- General Tab ---
        gen = QWidget()
        form = QFormLayout(gen)
        form.setSpacing(8)
        form.addRow("Name:", QLabel(entry.name))
        form.addRow("Type:", QLabel(entry.mime_type))
        form.addRow("Location:", self._selectable(str(entry.path.parent)))
        if not entry.is_dir:
            form.addRow("Size:", QLabel(f"{format_size(entry.size)} ({entry.size:,} bytes)"))
        else:
            self._folder_sz_lbl = QLabel("Calculating...")
            form.addRow("Contents:", self._folder_sz_lbl)
            self._calc_folder_size()
        form.addRow("Modified:", QLabel(format_timestamp(entry.modified)))
        form.addRow("Created:", QLabel(format_timestamp(entry.created)))
        form.addRow("Hidden:", QLabel("Yes" if entry.is_hidden else "No"))
        if entry.is_symlink:
            form.addRow("Symlink Target:", self._selectable(entry.symlink_target or "(broken)"))
        apps = core.mime.apps_for_mime(entry.mime_type)
        app_names = ", ".join(a.name for a in apps[:4]) if apps else "Default system handler"
        form.addRow("Associations:", QLabel(app_names))
        tabs.addTab(gen, "General")

        # --- Permissions Tab ---
        perm_tab = QWidget()
        p_lay = QVBoxLayout(perm_tab)
        try:
            perm = read_permissions(entry.path)
        except OSError as exc:
            p_lay.addWidget(QLabel(f"Unable to read permissions: {exc}"))
            perm = None

        if perm is not None:
            owner_lbl = QLabel(f"Owner: {perm.owner}   ·   Group: {perm.group}   ·   Mode: {perm.symbolic_str} ({perm.octal_str})")
            p_lay.addWidget(owner_lbl)

            grid_box = QGroupBox("POSIX Access Bits")
            grid = QGridLayout(grid_box)
            grid.addWidget(QLabel("Scope"), 0, 0)
            grid.addWidget(QLabel("Read"), 0, 1)
            grid.addWidget(QLabel("Write"), 0, 2)
            grid.addWidget(QLabel("Execute"), 0, 3)

            self._bits: dict[tuple[str, str], QCheckBox] = {}
            rows = [
                ("Owner", perm.user_read, perm.user_write, perm.user_exec),
                ("Group", perm.group_read, perm.group_write, perm.group_exec),
                ("Others", perm.other_read, perm.other_write, perm.other_exec),
            ]
            for r_idx, (scope, rd, wr, ex) in enumerate(rows, 1):
                grid.addWidget(QLabel(scope), r_idx, 0)
                for c_idx, (bit_name, val) in enumerate((("r", rd), ("w", wr), ("x", ex)), 1):
                    cb = QCheckBox()
                    cb.setChecked(val)
                    cb.toggled.connect(self._sync_octal_preview)
                    self._bits[(scope, bit_name)] = cb
                    grid.addWidget(cb, r_idx, c_idx)

            p_lay.addWidget(grid_box)

            oct_row = QHBoxLayout()
            oct_row.addWidget(QLabel("Octal Mode:"))
            self._octal_lbl = QLabel(perm.octal_str)
            self._octal_lbl.setStyleSheet("font-weight: 700;")
            oct_row.addWidget(self._octal_lbl)
            oct_row.addStretch(1)
            btn_apply = QPushButton("Apply Permissions")
            btn_apply.setObjectName("PrimaryButton")
            btn_apply.clicked.connect(self._apply_permissions)
            oct_row.addWidget(btn_apply)
            p_lay.addLayout(oct_row)
            p_lay.addStretch(1)

        tabs.addTab(perm_tab, "Permissions")

        # --- Hashes Tab ---
        hash_tab = QWidget()
        h_lay = QVBoxLayout(hash_tab)
        self._hash_edits: dict[str, QLineEdit] = {}
        h_form = QFormLayout()
        for alg in ("MD5", "SHA1", "SHA256"):
            ed = QLineEdit()
            ed.setReadOnly(True)
            ed.setPlaceholderText("Click Compute Hashes")
            self._hash_edits[alg] = ed
            h_form.addRow(f"{alg}:", ed)
        h_lay.addLayout(h_form)
        btn_hash = QPushButton("Compute Checksums")
        btn_hash.setEnabled(not entry.is_dir)
        btn_hash.clicked.connect(self._compute_hashes)
        h_lay.addWidget(btn_hash, alignment=Qt.AlignmentFlag.AlignLeft)
        h_lay.addStretch(1)
        tabs.addTab(hash_tab, "Hashes")

        tabs.setCurrentIndex(max(0, min(initial_tab, tabs.count() - 1)))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._pending_folder = ""
        self._pending_hashes: dict[str, str] | None = None
        self._async_ready.connect(self._poll)

    @staticmethod
    def _selectable(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return lbl

    def _sync_octal_preview(self) -> None:
        self._octal_lbl.setText(f"{self._compute_mode_int():04o}")

    def _compute_mode_int(self) -> int:
        mode = 0
        mapping = {
            ("Owner", "r"): stat.S_IRUSR,
            ("Owner", "w"): stat.S_IWUSR,
            ("Owner", "x"): stat.S_IXUSR,
            ("Group", "r"): stat.S_IRGRP,
            ("Group", "w"): stat.S_IWGRP,
            ("Group", "x"): stat.S_IXGRP,
            ("Others", "r"): stat.S_IROTH,
            ("Others", "w"): stat.S_IWOTH,
            ("Others", "x"): stat.S_IXOTH,
        }
        for key, flag in mapping.items():
            if self._bits[key].isChecked():
                mode |= flag
        return mode

    def _apply_permissions(self) -> None:
        try:
            apply_mode(self._entry.path, self._compute_mode_int())
            QMessageBox.information(self, "Permissions", "Permissions updated.")
        except OSError as exc:
            QMessageBox.warning(self, "Permissions Error", str(exc))

    def _calc_folder_size(self) -> None:
        def _work(ctx: TaskContext):
            return self._core.browser.calculate_folder_stats(self._entry.path, ctx=ctx)

        def _done(_rec, res):
            if not is_qt_valid(self):
                return
            if res:
                b, f, d = res
                with self._pending_lock:
                    self._pending_folder = f"{format_size(b)} ({f} files, {d} folders)"
                safe_emit(self, self._async_ready)

        self._core.tasks.submit(
            operation="Folder Size",
            title=f"Size of {self._entry.name}",
            fn=_work,
            source=str(self._entry.path),
            category="inspect",
            persist=False,
            on_done=_done,
        )

    def _compute_hashes(self) -> None:
        for ed in self._hash_edits.values():
            ed.setText("Computing...")

        def _work(ctx: TaskContext):
            return self._core.operations.compute_hashes(self._entry.path, ctx=ctx)

        def _done(_rec, res):
            if not is_qt_valid(self):
                return
            if isinstance(res, dict):
                with self._pending_lock:
                    self._pending_hashes = res
                safe_emit(self, self._async_ready)

        self._core.tasks.submit(
            operation="Hash",
            title=f"Hash {self._entry.name}",
            fn=_work,
            source=str(self._entry.path),
            category="inspect",
            indeterminate=False,
            on_done=_done,
        )

    def _poll(self) -> None:
        if not is_qt_valid(self):
            return
        with self._pending_lock:
            folder_txt = self._pending_folder
            self._pending_folder = ""
            hashes = self._pending_hashes
            self._pending_hashes = None
        if folder_txt and hasattr(self, "_folder_sz_lbl") and is_qt_valid(self._folder_sz_lbl):
            self._folder_sz_lbl.setText(folder_txt)
        if hashes is not None:
            for alg, val in hashes.items():
                ed = self._hash_edits.get(alg.upper())
                if ed and is_qt_valid(ed):
                    ed.setText(val)

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)
