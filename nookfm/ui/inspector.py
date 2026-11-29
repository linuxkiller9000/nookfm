"""Right Inspector Sidebar combining Overview, live Activity, and persistent History."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QMovie, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import FileEntry, format_size, human_file_type
from nookfm.previews.manager import PreviewData
from nookfm.tasks.manager import TaskContext
from nookfm.ui.activity_panel import ActivityPanel
from nookfm.ui.dnd import extract_local_paths_from_mime
from nookfm.ui.icons import category_icon
from nookfm.ui.media_player import SideViewMediaPlayer
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit

BUILTIN_OVERVIEW_ACTIONS: tuple[tuple[str, str], ...] = (
    ("rename", "Rename"),
    ("duplicate", "Duplicate"),
    ("compress_zip", "Zip"),
    ("extract_here", "Extract"),
    ("batch", "Batch"),
    ("terminal", "Terminal"),
    ("copy_path", "Copy Path"),
    ("perm_delete", "Shred"),
)


class _AddOverviewShortcutDialog(QDialog):
    """Dialog allowing the user to pin a built-in file action or custom shell command to Overview."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Overview Action Shortcut")
        self.resize(400, 230)

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Built-in File Action", "builtin")
        self.kind_combo.addItem("Custom Shell Command ({file}, {files}, {dir})", "command")
        self.kind_combo.currentIndexChanged.connect(self._sync_mode)

        self.builtin_combo = QComboBox()
        for aid, label in BUILTIN_OVERVIEW_ACTIONS:
            self.builtin_combo.addItem(label, aid)

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("e.g. Git Log, Edit in Helix, Upload")

        self.cmd_edit = QLineEdit()
        self.cmd_edit.setPlaceholderText("e.g. code {file}  or  exiftool {file}")

        self.term_cb = QCheckBox("Run inside terminal window")
        self._hint = QLabel("Placeholders: {file} = primary path, {files} = all selected, {dir} = current folder.")
        self._hint.setObjectName("SecondaryLabel")
        self._hint.setWordWrap(True)

        form.addRow("Shortcut Type:", self.kind_combo)
        form.addRow("Built-in Action:", self.builtin_combo)
        form.addRow("Button Label:", self.label_edit)
        form.addRow("Command:", self.cmd_edit)
        form.addRow("", self.term_cb)
        lay.addLayout(form)
        lay.addWidget(self._hint)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self._sync_mode()

    def _sync_mode(self) -> None:
        is_cmd = self.kind_combo.currentData() == "command"
        self.builtin_combo.setVisible(not is_cmd)
        self.label_edit.setVisible(is_cmd)
        self.cmd_edit.setVisible(is_cmd)
        self.term_cb.setVisible(is_cmd)
        self._hint.setVisible(is_cmd)

    def build_shortcut(self) -> Optional[dict[str, Any]]:
        kind = str(self.kind_combo.currentData())
        if kind == "builtin":
            aid = str(self.builtin_combo.currentData())
            lbl = self.builtin_combo.currentText()
            return {
                "id": f"ov_{uuid.uuid4().hex[:8]}",
                "kind": "builtin",
                "label": lbl,
                "action": aid,
                "command": "",
                "run_in_terminal": False,
            }
        cmd = self.cmd_edit.text().strip()
        if not cmd:
            return None
        lbl = self.label_edit.text().strip() or cmd.split()[0][:14]
        return {
            "id": f"ov_{uuid.uuid4().hex[:8]}",
            "kind": "command",
            "label": lbl,
            "action": "command",
            "command": cmd,
            "run_in_terminal": self.term_cb.isChecked(),
        }

    def done(self, result: int) -> None:
        clear_focus_safely(self)
        super().done(result)


class InspectorSidebar(QFrame):
    """Persistent, resizable Right Inspector Sidebar with Overview, Activity, and History tabs."""

    open_requested = Signal(Path)
    copy_requested = Signal(list)       # list[Path]
    cut_requested = Signal(list)        # list[Path]
    delete_requested = Signal(list)     # list[Path] -> moves to Trash safely
    convert_requested = Signal(list)
    properties_requested = Signal(Path)
    builtin_action_requested = Signal(str, list)   # action_id, list[Path]
    custom_command_requested = Signal(dict, list)  # shortcut_dict, list[Path]
    navigate_requested = Signal(Path)
    _async_ready = Signal()
    _git_diff_ready = Signal(str)

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self.setObjectName("InspectorPanel")
        self.setAcceptDrops(True)
        self._core = core
        self._current_entry: Optional[FileEntry] = None
        self._selected_entries: list[FileEntry] = []
        self._movie: Optional[QMovie] = None
        self._pending_lock = threading.Lock()
        self._pending_preview: Optional[tuple[int, Path, PreviewData]] = None
        self._pending_folder_text: Optional[tuple[int, Path, str]] = None
        self._pending_hash_text: Optional[tuple[Path, str]] = None
        self._inspect_seq: int = 0
        self._pending_inspect_entry: Optional[FileEntry] = None
        self._inspect_uncapped: bool = False

        self._inspect_timer = QTimer(self)
        self._inspect_timer.setSingleShot(True)
        self._inspect_timer.setInterval(90)
        self._inspect_timer.timeout.connect(self._run_debounced_inspect)
        self.destroyed.connect(self.cleanup)

        self.setMinimumWidth(220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        # --- OVERVIEW TAB (side-view) ---
        overview_scroll = QScrollArea()
        overview_scroll.setWidgetResizable(True)
        overview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        overview_scroll.setFrameShape(QFrame.Shape.NoFrame)
        overview_host = QWidget()
        overview_host.setMinimumWidth(0)
        ov_lay = QVBoxLayout(overview_host)
        ov_lay.setContentsMargins(10, 10, 10, 10)
        ov_lay.setSpacing(8)
        overview_scroll.setWidget(overview_host)

        self._preview_frame = QFrame()
        self._preview_frame.setObjectName("Card")
        self._preview_frame.setMinimumWidth(0)
        pf_lay = QVBoxLayout(self._preview_frame)
        pf_lay.setContentsMargins(8, 8, 8, 8)
        self._preview_img = QLabel()
        self._preview_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_img.setMinimumHeight(140)
        self._preview_img.setMinimumWidth(0)
        self._preview_img.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._preview_text = QPlainTextEdit()
        self._preview_text.setReadOnly(True)
        self._preview_text.setMaximumHeight(190)
        self._preview_text.hide()
        self._preview_md = QTextBrowser()
        self._preview_md.setMaximumHeight(190)
        self._preview_md.hide()
        self._media_player = SideViewMediaPlayer(compact=True, parent=self._preview_frame)
        self._media_player.apply_look(core.config)
        self._media_player.hide()
        pf_lay.addWidget(self._preview_img)
        pf_lay.addWidget(self._preview_text)
        pf_lay.addWidget(self._preview_md)
        pf_lay.addWidget(self._media_player)
        ov_lay.addWidget(self._preview_frame)

        self._title_lbl = QLabel("No selection")
        self._title_lbl.setWordWrap(True)
        self._title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._title_lbl.setStyleSheet("font-weight: 700; font-size: 11pt;")
        self._sub_lbl = QLabel("Select a file or folder to inspect")
        self._sub_lbl.setObjectName("SecondaryLabel")
        self._sub_lbl.setWordWrap(True)
        self._sub_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ov_lay.addWidget(self._title_lbl)
        ov_lay.addWidget(self._sub_lbl)

        # Primary selected-file shortcut rows (Open, Copy, Cut | Delete, Convert, Hashes | Props)
        actions_grid = QGridLayout()
        actions_grid.setSpacing(4)
        self._btn_open = QPushButton("Open")
        self._btn_copy = QPushButton("Copy")
        self._btn_cut = QPushButton("Cut")
        self._btn_delete = QPushButton("Delete")
        self._btn_convert = QPushButton("Convert")
        self._btn_hash = QPushButton("Hashes")
        self._btn_props = QPushButton("Props")

        self._core_action_buttons = (
            self._btn_open,
            self._btn_copy,
            self._btn_cut,
            self._btn_delete,
            self._btn_convert,
            self._btn_hash,
            self._btn_props,
        )
        for idx, b in enumerate(self._core_action_buttons):
            b.setStyleSheet("font-size: 8.5pt; padding: 4px 5px;")
            b.setMinimumWidth(0)
            b.setEnabled(False)
            actions_grid.addWidget(b, idx // 3, idx % 3)
        ov_lay.addLayout(actions_grid)

        self._btn_open.clicked.connect(lambda: self._current_entry and self.open_requested.emit(self._current_entry.path))
        self._btn_copy.clicked.connect(lambda: self._selected_paths() and self.copy_requested.emit(self._selected_paths()))
        self._btn_cut.clicked.connect(lambda: self._selected_paths() and self.cut_requested.emit(self._selected_paths()))
        self._btn_delete.clicked.connect(lambda: self._selected_paths() and self.delete_requested.emit(self._selected_paths()))
        self._btn_convert.clicked.connect(lambda: self._selected_paths() and self.convert_requested.emit(self._selected_paths()))
        self._btn_hash.clicked.connect(self._compute_hashes_async)
        self._btn_props.clicked.connect(lambda: self._current_entry and self.properties_requested.emit(self._current_entry.path))

        # User-customizable Overview shortcuts + '+' button
        self._custom_shortcuts_grid = QGridLayout()
        self._custom_shortcuts_grid.setSpacing(4)
        self._custom_shortcut_buttons: list[QPushButton] = []
        ov_lay.addLayout(self._custom_shortcuts_grid)
        self._rebuild_custom_shortcuts()

        # Metadata grid
        self._meta_card = QFrame()
        self._meta_card.setObjectName("Card")
        self._meta_card.setMinimumWidth(0)
        self._meta_grid = QGridLayout(self._meta_card)
        self._meta_grid.setContentsMargins(10, 10, 10, 10)
        self._meta_grid.setHorizontalSpacing(12)
        self._meta_grid.setVerticalSpacing(7)
        self._meta_grid.setColumnStretch(1, 1)
        ov_lay.addWidget(self._meta_card)

        self._extra_lbl = QLabel("")
        self._extra_lbl.setWordWrap(True)
        self._extra_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._extra_lbl.setObjectName("SecondaryLabel")
        self._extra_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ov_lay.addWidget(self._extra_lbl)
        ov_lay.addStretch(1)

        # --- ACTIVITY TAB (active running/queued/paused only) ---
        self.activity_panel = ActivityPanel(core, mode="activity", parent=self)
        self.activity_panel.navigate_requested.connect(self.navigate_requested.emit)

        # --- HISTORY TAB (completed, failed, cancelled) ---
        self.history_panel = ActivityPanel(core, mode="history", parent=self)
        self.history_panel.navigate_requested.connect(self.navigate_requested.emit)

        self._changes_view = QTextBrowser()
        self._changes_view.setObjectName("ChangesView")
        self._changes_view.setHtml("<div style='color:#94a3b8; padding:8px;'>Select a file to see its git changes.</div>")

        self.tabs.addTab(overview_scroll, "Overview")
        if bool(core.config.get("git.diff_in_panel", True)):
            self.tabs.addTab(self._changes_view, "Changes")
        self.tabs.addTab(self.activity_panel, "Activity")
        self.tabs.addTab(self.history_panel, "History")

        wanted = core.config.get("sidebars.right_tabs", ["overview", "changes", "activity", "history"]) or []
        wanted = {str(w) for w in wanted} if isinstance(wanted, (list, tuple, set)) else set()
        pinned = str(core.config.get("sidebars.right_pinned_tab", "") or "")
        for index in range(self.tabs.count()):
            label = self.tabs.tabText(index).strip().lower()
            if label in wanted or label == pinned:
                continue
            self.tabs.setTabVisible(index, False)

        default_tab = core.config.get("sidebars.default_right_tab", "overview")
        tab_idx = {"overview": 0, "changes": 1, "activity": 2, "history": 3}.get(str(default_tab), 0)
        self.tabs.setCurrentIndex(tab_idx)

        # Zero-polling signal bridge from worker threads onto GUI thread
        self._async_ready.connect(self._flush_async_results)
        self._git_diff_ready.connect(self._show_git_diff_html)
        self._git_seq = 0

    def _load_git_changes(self, entry: Optional[FileEntry]) -> None:
        """Fetch the diff for the selected file off the UI thread."""
        self._git_seq += 1
        seq = self._git_seq
        if entry is None:
            self._changes_view.setHtml(
                "<div style='color:#94a3b8; padding:8px;'>Select a file to see its git changes.</div>"
            )
            return
        from nookfm.git.status import find_repo_root, git_available

        if not git_available():
            self._changes_view.setHtml("<div style='color:#94a3b8; padding:8px;'>git is not installed.</div>")
            return
        if find_repo_root(entry.path) is None:
            self._changes_view.setHtml(
                "<div style='color:#94a3b8; padding:8px;'>This folder is not a git repository.</div>"
            )
            return
        if entry.is_dir:
            self._changes_view.setHtml(
                "<div style='color:#94a3b8; padding:8px;'>Folders have no diff. Select a file.</div>"
            )
            return
        self._changes_view.setHtml("<div style='color:#94a3b8; padding:8px;'>Reading git diff...</div>")
        future = self._core.git.diff_async(
            None, entry.path, False, int(self._core.config.get("git.diff_context", 3))
        )
        future.add_done_callback(
            lambda fut: safe_emit(self, self._git_diff_ready, str(fut.result()) if not fut.exception() else "")
            if seq == self._git_seq
            else None
        )

    def _show_git_diff_html(self, text: str) -> None:
        from nookfm.ui.dialogs.diff import diff_to_html

        self._changes_view.setHtml(diff_to_html(text or "No changes in this file."))

    def show_git_changes_for(self, entries: list[FileEntry]) -> None:
        """Open the panel on the Changes tab for the current selection."""
        self.tabs.setCurrentWidget(self._changes_view)
        self._load_git_changes(entries[0] if entries else self._current_entry)

    def _selected_paths(self) -> list[Path]:
        if self._selected_entries:
            return [e.path for e in self._selected_entries]
        if self._current_entry is not None:
            return [self._current_entry.path]
        return []

    def _rebuild_custom_shortcuts(self) -> None:
        clear_focus_safely(getattr(self, "_meta_card", None))
        for b in self._custom_shortcut_buttons:
            clear_focus_safely(b)
        while self._custom_shortcuts_grid.count():
            it = self._custom_shortcuts_grid.takeAt(0)
            if it.widget():
                w = it.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._custom_shortcut_buttons.clear()

        saved = list(self._core.config.get("sidebars.overview_shortcuts", []) or [])
        has_sel = bool(self._selected_paths())
        col_count = 3

        for idx, sc in enumerate(saved):
            if not isinstance(sc, dict):
                continue
            label = str(sc.get("label", "Action") or "Action")
            sc_id = str(sc.get("id", ""))
            btn = QPushButton(label)
            btn.setStyleSheet("font-size: 8.5pt; padding: 4px 6px;")
            btn.setMinimumWidth(0)
            btn.setToolTip(
                sc.get("command") or f"Run {label} on selected file(s) (Right-click to remove)"
            )
            btn.setEnabled(has_sel or sc.get("action") == "terminal")
            btn.clicked.connect(lambda _=False, item=dict(sc): self._trigger_custom_shortcut(item))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, b=btn, sid=sc_id: self._show_custom_btn_menu(b, pos, sid)
            )
            self._custom_shortcut_buttons.append(btn)
            self._custom_shortcuts_grid.addWidget(btn, idx // col_count, idx % col_count)

        add_idx = len(self._custom_shortcut_buttons)
        btn_add = QPushButton("+")
        btn_add.setObjectName("GhostButton")
        btn_add.setToolTip("Add a shortcut button to Overview (Rename, Compress, Terminal, or Custom Command)")
        btn_add.setStyleSheet("font-size: 9.5pt; font-weight: 700; padding: 3px 8px;")
        btn_add.clicked.connect(self._open_add_shortcut_dialog)
        self._custom_shortcuts_grid.addWidget(btn_add, add_idx // col_count, add_idx % col_count)

    def _sync_custom_button_states(self) -> None:
        has_sel = bool(self._selected_paths())
        saved = list(self._core.config.get("sidebars.overview_shortcuts", []) or [])
        for btn, sc in zip(self._custom_shortcut_buttons, saved):
            allow_empty = isinstance(sc, dict) and sc.get("action") == "terminal"
            btn.setEnabled(has_sel or allow_empty)

    def _show_custom_btn_menu(self, btn: QPushButton, pos, sc_id: str) -> None:
        menu = QMenu(self)
        menu.addAction("Remove Shortcut", lambda: self._remove_custom_shortcut(sc_id))
        menu.exec(btn.mapToGlobal(pos))

    def _open_add_shortcut_dialog(self) -> None:
        dlg = _AddOverviewShortcutDialog(self)
        if dlg.exec():
            item = dlg.build_shortcut()
            if item:
                saved = list(self._core.config.get("sidebars.overview_shortcuts", []) or [])
                saved.append(item)
                self._core.config.set("sidebars.overview_shortcuts", saved)
                self._rebuild_custom_shortcuts()

    def _remove_custom_shortcut(self, sc_id: str) -> None:
        saved = [
            sc for sc in (self._core.config.get("sidebars.overview_shortcuts", []) or [])
            if not (isinstance(sc, dict) and str(sc.get("id", "")) == sc_id)
        ]
        self._core.config.set("sidebars.overview_shortcuts", saved)
        self._rebuild_custom_shortcuts()

    def _trigger_custom_shortcut(self, sc: dict[str, Any]) -> None:
        paths = self._selected_paths()
        if sc.get("kind") == "command":
            self.custom_command_requested.emit(sc, paths)
        else:
            self.builtin_action_requested.emit(str(sc.get("action", "")), paths)

    def apply_look(self, config) -> None:
        """Take the panel's look from the registry and match the theme's light or dark palette."""
        from nookfm.design.parts import atlas_qss_for, part_style, set_style_if_changed

        self._media_player.apply_look(config)
        if part_style(config, "inspector") == "atlas":
            self.setObjectName("Inspector")
            self.setAttribute(Qt.WA_StyledBackground, True)
            set_style_if_changed(self, atlas_qss_for(config, "inspector"))
        else:
            self.setObjectName("InspectorPanel")
            set_style_if_changed(self, "")
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    def show_activity_tab(self) -> None:
        self.tabs.setCurrentIndex(1)

    def show_history_tab(self) -> None:
        self.tabs.setCurrentIndex(2)

    def release_resources(self, *, full: bool = False) -> None:
        try:
            self._inspect_timer.stop()
        except Exception:
            pass
        if self._movie is not None:
            self._movie.stop()
            self._movie = None
        if is_qt_valid(self._media_player):
            self._media_player.stop_and_release(release_audio=full)

    def cleanup(self) -> None:
        mark_destroyed(self)
        self._inspect_seq += 1
        self.release_resources(full=True)
        for panel_name in ("activity_panel", "history_panel"):
            p = getattr(self, panel_name, None)
            if p is not None:
                p.cleanup()

    def hideEvent(self, event) -> None:
        self.release_resources(full=False)
        super().hideEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            entries = [e for p in paths if (e := self._core.browser.stat_entry(p)) is not None]
            if entries:
                self.inspect_selection(entries)
                event.acceptProposedAction()

    def inspect_selection(
        self,
        entries: list[FileEntry],
        *,
        immediate: bool = False,
        uncapped_folder: bool = False,
    ) -> None:
        self._selected_entries = list(entries)
        primary = entries[0] if entries else None
        self.inspect_entry(primary, immediate=immediate, uncapped_folder=uncapped_folder, keep_selection=True)
        if len(entries) > 1:
            total_b = sum(e.size for e in entries if not e.is_dir)
            self._title_lbl.setText(f"{len(entries)} items selected")
            self._sub_lbl.setText(f"Primary: {entries[0].name} · Total: {format_size(total_b)}")

    def inspect_entry(
        self,
        entry: Optional[FileEntry],
        *,
        immediate: bool = False,
        uncapped_folder: bool = False,
        keep_selection: bool = False,
    ) -> None:
        self._inspect_seq += 1
        self._load_git_changes(entry)
        self._current_entry = entry
        if not keep_selection:
            self._selected_entries = [entry] if entry is not None else []
        self._inspect_timer.stop()
        self.release_resources()
        self._media_player.hide()
        self._extra_lbl.setText("")

        if entry is None:
            self._pending_inspect_entry = None
            self._title_lbl.setText("No selection")
            self._sub_lbl.setText("Select a file or folder to inspect")
            self._preview_text.hide()
            self._preview_md.hide()
            self._preview_img.show()
            self._preview_img.setPixmap(category_icon("folder", size=56).pixmap(56, 56))
            self._populate_metadata({})
            for b in self._core_action_buttons:
                b.setEnabled(False)
            self._sync_custom_button_states()
            return

        for b in (
            self._btn_open,
            self._btn_copy,
            self._btn_cut,
            self._btn_delete,
            self._btn_convert,
            self._btn_props,
        ):
            b.setEnabled(True)
        self._btn_hash.setEnabled(not entry.is_dir)
        self._sync_custom_button_states()
        self._title_lbl.setText(self._wrap_title_text(entry.name))
        self._sub_lbl.setText(f"{human_file_type(entry)}" if entry.is_dir else f"{human_file_type(entry)} · {format_size(entry.size)}")

        self._pending_inspect_entry = entry
        self._inspect_uncapped = uncapped_folder
        if immediate:
            self._run_debounced_inspect()
        else:
            self._inspect_timer.start()

    def _run_debounced_inspect(self) -> None:
        entry = self._pending_inspect_entry
        if entry is None:
            return
        seq = self._inspect_seq
        target_path = entry.path
        uncapped = self._inspect_uncapped

        def _build(_ctx: TaskContext) -> Optional[PreviewData]:
            if seq != self._inspect_seq:
                return None
            data = self._core.previews.build_preview(entry, generate_thumb=True)
            if seq != self._inspect_seq:
                return None
            plugin_meta = self._core.plugins.collect_metadata(entry)
            if plugin_meta:
                data.metadata.update(plugin_meta)
            return data

        def _done(_rec, result):
            if not is_qt_valid(self) or not isinstance(result, PreviewData):
                return
            if seq != self._inspect_seq:
                return
            with self._pending_lock:
                self._pending_preview = (seq, target_path, result)
            safe_emit(self, self._async_ready)

        self._core.tasks.submit(
            operation="Preview",
            title=f"Inspect {entry.name}",
            fn=_build,
            source=str(entry.path),
            category="inspect",
            persist=False,
            retryable=False,
            on_done=_done,
        )

        # Async folder size calculation (bounded on quick selection so / or ~ never freezes disk IO)
        if entry.is_dir and self._core.config.get("files.calculate_folder_sizes", True):
            def _calc_folder(ctx: TaskContext):
                if seq != self._inspect_seq or not is_qt_valid(self):
                    return None
                if uncapped:
                    return self._core.browser.calculate_folder_stats(entry.path, ctx=ctx)
                return self._core.browser.calculate_folder_stats(
                    entry.path,
                    ctx=ctx,
                    max_entries=3000,
                    max_seconds=1.2,
                )

            def _folder_done(_rec, res):
                if not res or not is_qt_valid(self) or seq != self._inspect_seq:
                    return
                total_b, f_cnt, d_cnt = res
                txt = f"Folder Size: {format_size(total_b)} ({f_cnt} files, {d_cnt} subfolders)"
                with self._pending_lock:
                    self._pending_folder_text = (seq, target_path, txt)
                safe_emit(self, self._async_ready)

            self._core.tasks.submit(
                operation="Folder Size",
                title=f"Size of {entry.name}",
                fn=_calc_folder,
                source=str(entry.path),
                category="inspect",
                persist=False,
                retryable=False,
                on_done=_folder_done,
            )

    def _flush_async_results(self) -> None:
        if not is_qt_valid(self):
            return
        with self._pending_lock:
            prev_item = self._pending_preview
            self._pending_preview = None
            folder_item = self._pending_folder_text
            self._pending_folder_text = None
            hash_item = self._pending_hash_text
            self._pending_hash_text = None

        cur = self._current_entry
        if prev_item is not None:
            seq, target_path, data = prev_item
            if seq == self._inspect_seq and cur is not None and cur.path == target_path:
                self._render_preview(data)
        if folder_item is not None:
            seq, target_path, txt = folder_item
            if seq == self._inspect_seq and cur is not None and cur.path == target_path:
                self._extra_lbl.setText(txt)
        if hash_item is not None:
            target_path, txt = hash_item
            if cur is not None and cur.path == target_path:
                self._extra_lbl.setText(txt)

    def _render_preview(self, data: PreviewData) -> None:
        if len(self._selected_entries) <= 1:
            self._title_lbl.setText(self._wrap_title_text(data.title))
            self._sub_lbl.setText(data.subtitle)
        self._preview_text.hide()
        self._preview_md.hide()
        self._preview_img.hide()
        self._media_player.hide()

        if data.kind in ("audio", "video"):
            self._media_player.show()
            self._media_player.apply_prefs(
                autoplay=bool(self._core.config.get("media.autoplay", False)),
                loop=bool(self._core.config.get("media.loop", False)),
                volume=int(self._core.config.get("media.volume", 75) or 0),
                muted=bool(self._core.config.get("media.muted", False)),
                backend=str(self._core.config.get("media.video_backend", "auto") or "auto"),
                subtitles=bool(self._core.config.get("media.subtitles_auto", True)),
                play_siblings=bool(self._core.config.get("media.play_siblings", True)),
                speed=float(self._core.config.get("media.default_speed", 1.0) or 1.0),
            )
            self._media_player.load_media(
                data.path,
                is_video=(data.kind == "video"),
                duration_sec=data.duration_seconds,
                initial_thumb=data.thumbnail_path,
                thumbnails=self._core.thumbnails,
            )
        elif data.kind == "gif" and data.thumbnail_path and data.thumbnail_path.is_file():
            self._preview_img.show()
            movie = QMovie(str(data.thumbnail_path))
            if movie.isValid():
                self._movie = movie
                self._preview_img.setMovie(movie)
                movie.start()
            else:
                self._show_pixmap(data.thumbnail_path)
        elif data.thumbnail_path and data.thumbnail_path.is_file():
            self._preview_img.show()
            self._show_pixmap(data.thumbnail_path)
        elif data.kind == "markdown":
            self._preview_md.show()
            self._preview_md.setMarkdown(data.text_preview)
        elif data.kind == "text":
            self._preview_text.show()
            suffix = "\n\n[Truncated at 64 KiB for low-memory safety]" if data.text_truncated else ""
            self._preview_text.setPlainText(data.text_preview + suffix)
        elif data.kind == "archive":
            self._preview_text.show()
            lines = [f"{'[DIR] ' if m.is_dir else ''}{m.name} ({format_size(m.size)})" for m in data.archive_members[:80]]
            self._preview_text.setPlainText("\n".join(lines) or "(Empty archive)")
        else:
            self._preview_img.show()
            cat = data.kind if data.kind in ("folder", "audio", "video", "pdf") else "file"
            self._preview_img.setPixmap(category_icon(cat, size=64).pixmap(64, 64))

        self._populate_metadata(data.metadata)
        if data.notes:
            self._extra_lbl.setText("\n".join(data.notes))

    @staticmethod
    def _wrap_title_text(text: str) -> str:
        # Insert soft break hints after '_' and '-' so long unspaced filenames wrap inside narrow inspector sidebars.
        return text.replace("_", "_\u200b").replace("-", "-\u200b").replace("/", "/\u200b")

    def _show_pixmap(self, img_path: Path) -> None:
        pix = QPixmap(str(img_path))
        if not pix.isNull():
            avail_w = max(140, min(220, (self.width() or 290) - 56))
            self._preview_img.setPixmap(pix.scaled(avail_w, 170, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def _populate_metadata(self, meta: dict) -> None:
        while self._meta_grid.count():
            it = self._meta_grid.takeAt(0)
            if it.widget():
                w = it.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for row, (k, v) in enumerate(meta.items()):
            kl = QLabel(f"{k}:")
            kl.setObjectName("MutedLabel")
            kl.setStyleSheet("font-size: 8.5pt;")
            kl.setMinimumWidth(72)
            vl = QLabel(str(v))
            vl.setWordWrap(True)
            vl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vl.setStyleSheet("font-size: 8.5pt;")
            self._meta_grid.addWidget(kl, row, 0, Qt.AlignmentFlag.AlignTop)
            self._meta_grid.addWidget(vl, row, 1)

    def _compute_hashes_async(self) -> None:
        if not self._current_entry or self._current_entry.is_dir:
            return
        target = self._current_entry.path
        self._extra_lbl.setText("Computing MD5, SHA-1, SHA-256...")

        def _work(ctx: TaskContext):
            return self._core.operations.compute_hashes(target, ctx=ctx)

        def _done(_rec, res):
            if not is_qt_valid(self) or not isinstance(res, dict):
                return
            txt = "\n".join(f"{alg.upper()}: {digest}" for alg, digest in res.items())
            with self._pending_lock:
                self._pending_hash_text = (target, txt)
            safe_emit(self, self._async_ready)

        self._core.tasks.submit(
            operation="Hash",
            title=f"Hash {target.name}",
            fn=_work,
            source=str(target),
            category="inspect",
            cancellable=True,
            indeterminate=False,
            on_done=_done,
        )
