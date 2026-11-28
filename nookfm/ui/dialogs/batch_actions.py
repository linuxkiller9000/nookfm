"""Dedicated native PySide6 Batch Actions dialogue for bulk rename, move, copy, symlinks, chmod & trash."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.batch import (
    BatchPreviewRow,
    RenameRule,
    execute_batch_chmod,
    execute_batch_rename,
    execute_batch_symlinks,
    plan_batch_rename,
    plan_batch_transfer,
)
from nookfm.filesystem.browser import format_size
from nookfm.filesystem.operations import ConflictAction
from nookfm.tasks.manager import TaskContext
from nookfm.ui.dnd import extract_local_paths_from_mime
from nookfm.ui.qt_safety import clear_focus_safely, mark_alive, mark_destroyed
from nookfm.ui.glyphs import glyph


class _DroppablePathEdit(QLineEdit):
    """QLineEdit that accepts dropped folders to populate destination path."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        if extract_local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            p = paths[0]
            self.setText(str(p if p.is_dir() else p.parent))
            event.acceptProposedAction()
            return
        super().dropEvent(event)


class _SelectionListWidget(QListWidget):
    """Selected items list supporting drag-and-drop addition of extra files/folders."""

    paths_dropped = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        if extract_local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            self.paths_dropped.emit(paths)
            event.acceptProposedAction()


class BatchActionsDialog(QDialog):
    """Dedicated native PySide6 Batch Actions center: Bulk Rename, Bulk Move, Bulk Copy, Symlink, Chmod & Trash."""

    batch_completed = Signal()

    TAB_RENAME = 0
    TAB_MOVE = 1
    TAB_COPY = 2
    TAB_TOOLS = 3

    def __init__(
        self,
        core: NookCoreApp,
        initial_paths: list[Path],
        current_dir: Path,
        initial_tab: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self._current_dir = current_dir
        self._paths: list[Path] = []

        self.setWindowTitle("Batch Actions — NookFM Native")
        self.resize(840, 560)
        self.setMinimumSize(680, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Top header banner
        header = QFrame()
        header.setObjectName("Card")
        hlay = QHBoxLayout(header)
        hlay.setContentsMargins(12, 8, 12, 8)
        self._summary_lbl = QLabel()
        self._summary_lbl.setStyleSheet("font-weight: 600;")
        btn_add_files = QPushButton("+ Add Files...")
        btn_add_files.clicked.connect(self._browse_add_files)
        btn_clear_unavail = QPushButton("Check All")
        btn_clear_unavail.clicked.connect(lambda: self._set_all_checked(True))
        btn_uncheck_all = QPushButton("Uncheck All")
        btn_uncheck_all.clicked.connect(lambda: self._set_all_checked(False))
        hlay.addWidget(self._summary_lbl, 1)
        hlay.addWidget(btn_add_files)
        hlay.addWidget(btn_clear_unavail)
        hlay.addWidget(btn_uncheck_all)
        root.addWidget(header)

        # Main horizontal splitter: Left queue | Right action tabs + live preview table
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        # Left pane: checkable file queue
        left_box = QWidget()
        llay = QVBoxLayout(left_box)
        llay.setContentsMargins(0, 0, 0, 0)
        llay.setSpacing(4)
        qlbl = QLabel("Selected Queue (drop extra files here)")
        qlbl.setObjectName("SecondaryLabel")
        self._queue_list = _SelectionListWidget()
        self._queue_list.itemChanged.connect(self._refresh_preview)
        self._queue_list.paths_dropped.connect(self._append_paths)
        llay.addWidget(qlbl)
        llay.addWidget(self._queue_list, 1)
        splitter.addWidget(left_box)

        # Right pane: Operation Tabs + Live Dry-Run Preview
        right_box = QWidget()
        rlay = QVBoxLayout(right_box)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(8)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_rename_tab(), "Bulk Rename")
        self._tabs.addTab(self._build_move_tab(), "Bulk Move")
        self._tabs.addTab(self._build_copy_tab(), "Bulk Copy")
        self._tabs.addTab(self._build_tools_tab(), "Symlink / Chmod / Trash")
        self._tabs.currentChanged.connect(lambda _: self._refresh_preview())
        rlay.addWidget(self._tabs)

        # Live dry-run preview table
        prev_lbl = QLabel("Live Preview (Before → After)")
        prev_lbl.setObjectName("SecondaryLabel")
        self._preview_table = QTableWidget(0, 3)
        self._preview_table.setHorizontalHeaderLabels(["Current Item", "Result / Destination", "Status"])
        self._preview_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._preview_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._preview_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._preview_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._preview_table.setAlternatingRowColors(True)
        rlay.addWidget(prev_lbl)
        rlay.addWidget(self._preview_table, 1)

        splitter.addWidget(right_box)
        splitter.setSizes([250, 560])

        # Bottom action bar
        foot = QHBoxLayout()
        self._status_lbl = QLabel("Ready")
        self._status_lbl.setObjectName("SecondaryLabel")
        self._btn_execute = QPushButton("Execute Batch Action")
        self._btn_execute.setObjectName("PrimaryButton")
        self._btn_execute.clicked.connect(self._execute_active_action)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        foot.addWidget(self._status_lbl, 1)
        foot.addWidget(btn_close)
        foot.addWidget(self._btn_execute)
        root.addLayout(foot)

        self._append_paths(initial_paths)
        if 0 <= initial_tab < self._tabs.count():
            self._tabs.setCurrentIndex(initial_tab)
        self._refresh_preview()

    # --- Tabs Construction ---
    def _build_rename_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(6)

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Text or regex pattern to match...")
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replacement text...")
        self.regex_cb = QCheckBox("Use Regular Expression")

        self.prefix_edit = QLineEdit()
        self.suffix_edit = QLineEdit()

        self.case_combo = QComboBox()
        self.case_combo.addItem("Keep Original Case", "keep")
        self.case_combo.addItem("lowercase", "lower")
        self.case_combo.addItem("UPPERCASE", "upper")
        self.case_combo.addItem("Title Case", "title")
        self.case_combo.addItem("snake_case", "snake")

        num_row = QHBoxLayout()
        self.num_cb = QCheckBox("Append Sequence Number")
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 99999)
        self.start_spin.setValue(1)
        self.start_spin.setPrefix("Start: ")
        self.pad_spin = QSpinBox()
        self.pad_spin.setRange(1, 6)
        self.pad_spin.setValue(3)
        self.pad_spin.setPrefix("Pad: ")
        num_row.addWidget(self.num_cb)
        num_row.addWidget(self.start_spin)
        num_row.addWidget(self.pad_spin)

        self.rename_conflict_combo = self._make_conflict_combo()

        form.addRow("Find:", self.find_edit)
        form.addRow("Replace:", self.replace_edit)
        form.addRow("", self.regex_cb)
        form.addRow("Prefix:", self.prefix_edit)
        form.addRow("Suffix:", self.suffix_edit)
        form.addRow("Case:", self.case_combo)
        form.addRow("Numbering:", num_row)
        form.addRow("On Conflict:", self.rename_conflict_combo)

        for le in (self.find_edit, self.replace_edit, self.prefix_edit, self.suffix_edit):
            le.textChanged.connect(self._refresh_preview)
        self.regex_cb.toggled.connect(self._refresh_preview)
        self.num_cb.toggled.connect(self._refresh_preview)
        self.case_combo.currentIndexChanged.connect(self._refresh_preview)
        self.rename_conflict_combo.currentIndexChanged.connect(self._refresh_preview)
        self.start_spin.valueChanged.connect(self._refresh_preview)
        self.pad_spin.valueChanged.connect(self._refresh_preview)
        return w

    def _build_transfer_controls(self, action_label: str) -> tuple[QWidget, _DroppablePathEdit, QComboBox, QCheckBox]:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(8)

        dest_row = QHBoxLayout()
        edit = _DroppablePathEdit(str(self._current_dir))
        edit.setPlaceholderText("Enter or drop target directory...")
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(lambda: self._pick_dest_dir(edit))
        btn_preset = QPushButton("Quick Folder ▾")
        btn_preset.clicked.connect(lambda: self._pick_preset_dir(edit, btn_preset))
        dest_row.addWidget(edit, 1)
        dest_row.addWidget(btn_preset)
        dest_row.addWidget(btn_browse)

        conflict_cb = self._make_conflict_combo()
        mkdir_cb = QCheckBox(f"Create destination directory automatically before {action_label}")
        mkdir_cb.setChecked(True)

        form.addRow("Destination:", dest_row)
        form.addRow("On Conflict:", conflict_cb)
        form.addRow("", mkdir_cb)

        edit.textChanged.connect(self._refresh_preview)
        conflict_cb.currentIndexChanged.connect(self._refresh_preview)
        return w, edit, conflict_cb, mkdir_cb

    def _build_move_tab(self) -> QWidget:
        w, self.move_dest_edit, self.move_conflict_combo, self.move_mkdir_cb = self._build_transfer_controls("moving")
        return w

    def _build_copy_tab(self) -> QWidget:
        w, self.copy_dest_edit, self.copy_conflict_combo, self.copy_mkdir_cb = self._build_transfer_controls("copying")
        return w

    def _build_tools_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(8)

        self.tool_mode_combo = QComboBox()
        self.tool_mode_combo.addItem("Create Symbolic Links in Destination Folder", "symlink")
        self.tool_mode_combo.addItem("Duplicate Selected Items in Place", "duplicate")
        self.tool_mode_combo.addItem("Apply POSIX Permissions (chmod)", "chmod")
        self.tool_mode_combo.addItem("Move Selected Items to Trash", "trash")

        dest_row = QHBoxLayout()
        self.sym_dest_edit = _DroppablePathEdit(str(self._current_dir))
        btn_sym_browse = QPushButton("Browse...")
        btn_sym_browse.clicked.connect(lambda: self._pick_dest_dir(self.sym_dest_edit))
        dest_row.addWidget(self.sym_dest_edit, 1)
        dest_row.addWidget(btn_sym_browse)

        self.chmod_combo = QComboBox()
        self.chmod_combo.addItem("0755 (Executable script/program)", 0o755)
        self.chmod_combo.addItem("0644 (Standard readable file)", 0o644)
        self.chmod_combo.addItem("0700 (Private executable / folder)", 0o700)
        self.chmod_combo.addItem("0600 (Private read/write file)", 0o600)

        form.addRow("Batch Action:", self.tool_mode_combo)
        form.addRow("Symlink Folder:", dest_row)
        form.addRow("Permission Mode:", self.chmod_combo)

        self.tool_mode_combo.currentIndexChanged.connect(self._refresh_preview)
        self.sym_dest_edit.textChanged.connect(self._refresh_preview)
        self.chmod_combo.currentIndexChanged.connect(self._refresh_preview)
        return w

    @staticmethod
    def _make_conflict_combo() -> QComboBox:
        cb = QComboBox()
        cb.addItem("Auto-Rename (keep both)", ConflictAction.RENAME)
        cb.addItem("Skip Existing", ConflictAction.SKIP)
        cb.addItem("Replace Existing", ConflictAction.REPLACE)
        return cb

    # --- Selection & Helpers ---
    def _append_paths(self, new_paths: list[Path]) -> None:
        existing = set(self._paths)
        added = False
        for p in new_paths:
            if p not in existing and (p.exists() or p.is_symlink()):
                existing.add(p)
                self._paths.append(p)
                item = QListWidgetItem(f"{glyph('folder') + ' ' if p.is_dir() else ''}{p.name}")
                item.setToolTip(str(p))
                item.setData(Qt.ItemDataRole.UserRole, p)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                self._queue_list.addItem(item)
                added = True
        if added:
            self._refresh_preview()

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self._queue_list.blockSignals(True)
        for i in range(self._queue_list.count()):
            self._queue_list.item(i).setCheckState(state)
        self._queue_list.blockSignals(False)
        self._refresh_preview()

    def active_paths(self) -> list[Path]:
        out: list[Path] = []
        for i in range(self._queue_list.count()):
            it = self._queue_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                p = it.data(Qt.ItemDataRole.UserRole)
                if isinstance(p, Path):
                    out.append(p)
        return out

    def _browse_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Add Files to Batch Queue", str(self._current_dir))
        if files:
            self._append_paths([Path(f) for f in files])

    def _pick_dest_dir(self, target_edit: QLineEdit) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Destination Directory", target_edit.text() or str(self._current_dir))
        if d:
            target_edit.setText(d)

    def _pick_preset_dir(self, target_edit: QLineEdit, anchor_btn: QPushButton) -> None:
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        seen: set[Path] = set()
        candidates: list[tuple[str, Path]] = [("Current Folder", self._current_dir), ("Home", Path.home())]
        for name, p in self._core.bookmarks.xdg_places().items():
            candidates.append((name, p))
        for z_entry in self._core.zoxide.query("", limit=8):
            candidates.append((f"zoxide: {z_entry.path.name or z_entry.path}", z_entry.path))
        for label, p in candidates:
            if p.is_dir() and p not in seen:
                seen.add(p)
                menu.addAction(f"{label}  ({p})", lambda path=p: target_edit.setText(str(path)))
        menu.exec(anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft()))

    def _current_rename_rule(self) -> RenameRule:
        return RenameRule(
            find_text=self.find_edit.text(),
            replace_text=self.replace_edit.text(),
            use_regex=self.regex_cb.isChecked(),
            prefix=self.prefix_edit.text(),
            suffix=self.suffix_edit.text(),
            case_mode=str(self.case_combo.currentData()),
            add_numbering=self.num_cb.isChecked(),
            start_number=self.start_spin.value(),
            zero_pad=self.pad_spin.value(),
        )

    def _refresh_preview(self) -> None:
        selected = self.active_paths()
        total_b = 0
        for p in selected:
            try:
                if not p.is_dir():
                    total_b += p.stat().st_size
            except OSError:
                pass
        self._summary_lbl.setText(f"Batch Queue: {len(selected)} / {len(self._paths)} item(s) checked ({format_size(total_b)})")

        tab = self._tabs.currentIndex()
        rows: list[BatchPreviewRow] = []
        if tab == self.TAB_RENAME:
            rows = plan_batch_rename(selected, self._current_rename_rule(), self.rename_conflict_combo.currentData())
        elif tab == self.TAB_MOVE:
            dst = Path(self.move_dest_edit.text().strip() or str(self._current_dir)).expanduser()
            rows = plan_batch_transfer(selected, dst, "move", self.move_conflict_combo.currentData())
        elif tab == self.TAB_COPY:
            dst = Path(self.copy_dest_edit.text().strip() or str(self._current_dir)).expanduser()
            rows = plan_batch_transfer(selected, dst, "copy", self.copy_conflict_combo.currentData())
        else:
            mode = str(self.tool_mode_combo.currentData())
            if mode == "symlink":
                dst = Path(self.sym_dest_edit.text().strip() or str(self._current_dir)).expanduser()
                rows = plan_batch_transfer(selected, dst, "symlink", ConflictAction.RENAME)
            elif mode == "duplicate":
                rows = [
                    BatchPreviewRow(
                        p,
                        p.with_name(f"{p.name if p.is_dir() else p.stem} (copy){'' if p.is_dir() else p.suffix}"),
                        "duplicate",
                        "ok",
                        "Ready",
                    )
                    for p in selected
                ]
            elif mode == "chmod":
                oct_str = oct(int(self.chmod_combo.currentData()))[2:].zfill(4)
                rows = [BatchPreviewRow(p, p, "chmod", "ok", f"Mode -> {oct_str}") for p in selected]
            else:
                rows = [BatchPreviewRow(p, Path("Trash") / p.name, "trash", "ok", "Move to Trash") for p in selected]

        self._preview_table.setRowCount(len(rows))
        ready_cnt = 0
        err_cnt = 0
        for r_idx, row in enumerate(rows):
            self._preview_table.setItem(r_idx, 0, QTableWidgetItem(row.source.name))
            dest_display = row.destination.name if tab == self.TAB_RENAME else str(row.destination)
            self._preview_table.setItem(r_idx, 1, QTableWidgetItem(dest_display))
            st_item = QTableWidgetItem(row.note or row.status)
            self._preview_table.setItem(r_idx, 2, st_item)
            if row.status == "ok":
                ready_cnt += 1
            elif row.status in ("error", "conflict"):
                err_cnt += 1

        self._btn_execute.setEnabled(bool(selected) and err_cnt == 0 and (ready_cnt > 0 or tab != self.TAB_RENAME))
        self._status_lbl.setText(f"{ready_cnt} action(s) ready" + (f" · {err_cnt} conflict/error" if err_cnt else ""))

    # --- Execution ---
    def _execute_active_action(self) -> None:
        selected = self.active_paths()
        if not selected:
            return
        tab = self._tabs.currentIndex()

        if tab == self.TAB_RENAME:
            try:
                changed = execute_batch_rename(
                    selected,
                    self._current_rename_rule(),
                    conflict_action=self.rename_conflict_combo.currentData(),
                )
                self._core.events.emit("ui.notify", {"message": f"Bulk renamed {len(changed)} item(s)", "level": "info"})
                self.batch_completed.emit()
                self.accept()
            except Exception as exc:
                QMessageBox.warning(self, "Bulk Rename Error", str(exc))
            return

        if tab == self.TAB_MOVE:
            dst = Path(self.move_dest_edit.text().strip()).expanduser()
            conflict_act: ConflictAction = self.move_conflict_combo.currentData()
            if self.move_mkdir_cb.isChecked():
                dst.mkdir(parents=True, exist_ok=True)
            events = self._core.events
            ops = self._core.operations
            count = len(selected)

            def _on_move_done(*_args) -> None:
                events.emit("batch.completed")
                events.emit("ui.notify", {"message": f"Bulk moved {count} item(s)", "level": "info"})

            self._core.tasks.submit(
                operation="Batch Move",
                title=f"Bulk Move {count} item(s) -> {dst.name or dst}",
                fn=lambda ctx: ops.move_items(selected, dst, conflict_action=conflict_act, ctx=ctx),
                source=str(selected[0]),
                destination=str(dst),
                category="file",
                pausable=True,
                indeterminate=False,
                on_done=_on_move_done,
            )
            self.accept()
            return

        if tab == self.TAB_COPY:
            dst = Path(self.copy_dest_edit.text().strip()).expanduser()
            conflict_act = self.copy_conflict_combo.currentData()
            if self.copy_mkdir_cb.isChecked():
                dst.mkdir(parents=True, exist_ok=True)
            events = self._core.events
            ops = self._core.operations
            count = len(selected)

            def _on_copy_done(*_args) -> None:
                events.emit("batch.completed")
                events.emit("ui.notify", {"message": f"Bulk copied {count} item(s)", "level": "info"})

            self._core.tasks.submit(
                operation="Batch Copy",
                title=f"Bulk Copy {count} item(s) -> {dst.name or dst}",
                fn=lambda ctx: ops.copy_items(selected, dst, conflict_action=conflict_act, ctx=ctx),
                source=str(selected[0]),
                destination=str(dst),
                category="file",
                pausable=True,
                indeterminate=False,
                on_done=_on_copy_done,
            )
            self.accept()
            return

        # Tab 3: Symlink / Chmod / Trash
        mode = str(self.tool_mode_combo.currentData())
        if mode == "symlink":
            dst = Path(self.sym_dest_edit.text().strip() or str(self._current_dir)).expanduser()
            created = execute_batch_symlinks(self._core.operations, selected, dst, ConflictAction.RENAME)
            self._core.events.emit("ui.notify", {"message": f"Created {len(created)} symlink(s)", "level": "info"})
            self.batch_completed.emit()
            self.accept()
        elif mode == "duplicate":
            events = self._core.events
            ops = self._core.operations
            self._core.tasks.submit(
                operation="Duplicate",
                title=f"Duplicate {len(selected)} item(s)",
                fn=lambda ctx: ops.duplicate(selected, ctx=ctx),
                source=str(selected[0]),
                category="file",
                pausable=True,
                on_done=lambda *_: events.emit("batch.completed"),
            )
            self.accept()
        elif mode == "chmod":
            cnt = execute_batch_chmod(selected, int(self.chmod_combo.currentData()))
            self._core.events.emit("ui.notify", {"message": f"Updated permissions on {cnt} item(s)", "level": "info"})
            self.batch_completed.emit()
            self.accept()
        elif mode == "trash":
            if self._core.config.get("general.confirm_trash", False):
                ans = QMessageBox.question(self, "Move to Trash", f"Move {len(selected)} item(s) to Trash?")
                if ans != QMessageBox.StandardButton.Yes:
                    return
            events = self._core.events
            ops = self._core.operations
            self._core.tasks.submit(
                operation="Trash",
                title=f"Batch Trash {len(selected)} item(s)",
                fn=lambda ctx: ops.trash_items(selected, ctx=ctx),
                source=str(selected[0]),
                category="file",
                on_done=lambda *_: events.emit("batch.completed"),
            )
            self.accept()

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)
