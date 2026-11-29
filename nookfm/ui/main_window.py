"""NookFM MainWindow: three-region file manager engineered for 1366x768 on Arch Linux (XFCE & Niri)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QByteArray, QEvent, QFileSystemWatcher, QItemSelectionModel, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QPushButton,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.core.async_scan import DirectoryScanner
from nookfm.core.undo import CopyAction, CreateAction, MoveAction, RenameAction, ReplaceUndo, TrashAction
from nookfm.design.components import NiceToast
from nookfm.filesystem.archives import create_archive, extract_archive, resolve_extract_here_dir
from nookfm.filesystem import home as home_mod
from nookfm.filesystem import tags as tags_mod
from nookfm.filesystem.browser import FileEntry, format_size
from nookfm.filesystem.operations import ConflictAction
from nookfm.ui.conflict_prompt import ConflictPrompt
from nookfm.filesystem.trash import TrashedItem
from nookfm.navigation.history import NavigationHistory
from nookfm.settings.window import SettingsWindow
from nookfm.tasks.manager import TaskContext
from nookfm.ui.context_menus import ContextMenuBuilder
from nookfm.ui.dialogs.search_panel import SearchPanel
from nookfm.ui.dnd import can_drop_onto_directory, resolve_drop_operation
from nookfm.ui.file_view import FileAreaWidget
from nookfm.ui.inspector import InspectorSidebar
from nookfm.ui.music_bar import MusicBar
from nookfm.ui.terminal_panel import TerminalPanel
from nookfm.ui.layouts import (
    DEFAULT_TOPBAR_ELEMENTS,
    normalize_split_orientation,
    resolve_layout,
    should_close_window_on_last_tab,
)
from nookfm.ui.navigation_sidebar import NavigationSidebar
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit
from nookfm.ui.shortcuts import create_global_shortcut_manager_qt
from nookfm.ui.split_pane import SplitPaneWidget
from nookfm.ui.tabs import CollapsibleTabHost, TabState, VerticalTabsRail
from nookfm.ui.toolbar import NookToolbar
from nookfm.ui.glyphs import glyph


class _TabSession:
    def __init__(self, path: Path, view_mode: str = "grid", special: str = "") -> None:
        self.state = TabState(path=path, view_mode=view_mode, is_trash=(special == "trash"), is_recent=(special == "recent"))
        self.history = NavigationHistory(path)
        self.special = special


class MainWindow(QMainWindow):
    """Primary NookFM browser window."""

    _all_windows: list["MainWindow"] = []
    _kept_music_bars: list = []
    _quitting = False
    _refresh_sig = Signal()
    _ev_config_sig = Signal(str)
    _ev_batch_sig = Signal()
    _ev_appearance_sig = Signal()
    _ev_notify_sig = Signal(str, str)
    _git_ready_sig = Signal(object)
    _video_details_sig = Signal(str, str)

    def __init__(self, core: NookCoreApp, start_path: Optional[Path] = None) -> None:
        super().__init__()
        mark_alive(self)
        self._core = core
        MainWindow._all_windows.append(self)
        self._video_details_sig.connect(self._on_video_details)

        self.setWindowTitle("NookFM")
        # Remember how the window was left; fall back to a size that fits 1366x768.
        saved_geometry = str(core.config.get("general.window_geometry", "") or "")
        restored = False
        if saved_geometry:
            try:
                restored = bool(self.restoreGeometry(QByteArray.fromBase64(saved_geometry.encode("ascii"))))
            except Exception:
                restored = False
        if not restored:
            self.resize(1260, 710)
        self.setMinimumSize(860, 540)

        self._tabs_data: list[_TabSession] = []
        self._closed_tabs: list[Path] = []
        self._shortcut_manager = None
        self._pending_refresh = False
        self._zen_chrome_revealed = False
        self._framed_canvas_active: Optional[bool] = None
        self._event_unsubs: list = []
        self._cleaned_up = False
        self._scanner = DirectoryScanner(core.browser, self)
        self._scanner.finished.connect(self._on_directory_ready)
        self._scanner.failed.connect(self._on_directory_failed)

        self._split_enabled: bool = False
        self._active_pane_id: str = "primary"
        self._split_orientation: str = normalize_split_orientation(
            str(core.config.get("appearance.split_orientation", "horizontal"))
        )
        self._secondary_session: _TabSession = _TabSession(
            path=Path.home(),
            view_mode=str(core.config.get("files.default_view", "grid")),
        )

        self._zen_hide_timer = QTimer(self)
        self._zen_hide_timer.setSingleShot(True)
        self._zen_hide_timer.setInterval(260)
        self._zen_hide_timer.timeout.connect(self._maybe_hide_zen_chrome)

        root = QWidget()
        root.setObjectName("NookRoot")
        self.setCentralWidget(root)
        root_lay = QVBoxLayout(root)
        self._root_layout = root_lay
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # Thin hover trigger shown when Zen Compact Mode auto-hides the top chrome
        self._zen_top_trigger = QFrame()
        self._zen_top_trigger.setObjectName("ZenTopHoverTrigger")
        self._zen_top_trigger.setFixedHeight(6)
        self._zen_top_trigger.setMouseTracking(True)
        self._zen_top_trigger.setToolTip("Hover top edge to reveal toolbar")
        self._zen_top_trigger.hide()
        root_lay.addWidget(self._zen_top_trigger)

        # Toolbar
        self.toolbar = NookToolbar(self)
        root_lay.addWidget(self.toolbar)

        # Collapsible single-tab / multi-tab bar host
        self.tab_host = CollapsibleTabHost(self)
        self.tab_bar = self.tab_host.tab_bar
        root_lay.addWidget(self.tab_host)

        # Install hover event filters only after all three widgets are initialized
        self._zen_top_trigger.installEventFilter(self)
        self.toolbar.installEventFilter(self)
        self.tab_host.installEventFilter(self)

        # Layout editor banner, shown while Ctrl+Shift+E edit mode is on
        self._layout_edit_active = False
        self._layout_banner = QFrame()
        self._layout_banner.setObjectName("LayoutBanner")
        lb = QHBoxLayout(self._layout_banner)
        lb.setContentsMargins(10, 4, 10, 4)
        lb.setSpacing(8)
        layout_info = QLabel("Layout editing: drag the edges between panels to resize them, then save or export the arrangement.")
        layout_info.setObjectName("SecondaryLabel")
        lb.addWidget(layout_info, 1)
        self._layout_combo = QComboBox()
        self._layout_combo.setMinimumWidth(150)
        self._layout_combo.setPlaceholderText("Saved layouts")
        self._layout_apply_btn = QPushButton("Apply")
        self._layout_apply_btn.setObjectName("PrimaryButton")
        self._layout_apply_btn.clicked.connect(self._apply_selected_layout)
        self._layout_delete_btn = QPushButton("Delete")
        self._layout_delete_btn.setObjectName("GhostButton")
        self._layout_delete_btn.clicked.connect(self._delete_selected_layout)
        self._layout_save_btn = QPushButton("Save current as...")
        self._layout_save_btn.setObjectName("GhostButton")
        self._layout_save_btn.clicked.connect(self._save_current_layout)
        self._layout_export_btn = QPushButton("Export...")
        self._layout_export_btn.setObjectName("GhostButton")
        self._layout_export_btn.clicked.connect(self._export_current_layout)
        self._layout_import_btn = QPushButton("Import...")
        self._layout_import_btn.setObjectName("GhostButton")
        self._layout_import_btn.clicked.connect(self._import_layout)
        self._layout_reset_btn = QPushButton("Reset")
        self._layout_reset_btn.setObjectName("GhostButton")
        self._layout_reset_btn.clicked.connect(self._reset_layout)
        self._layout_panel_btn = QPushButton("Right panel...")
        self._layout_panel_btn.setObjectName("GhostButton")
        self._layout_panel_btn.setToolTip("Choose the right panel's sections, order, size and action buttons")
        self._layout_panel_btn.clicked.connect(lambda: self.inspector.open_layout_editor())
        self._layout_done_btn = QPushButton("Done")
        self._layout_done_btn.setObjectName("PrimaryButton")
        self._layout_done_btn.clicked.connect(self.toggle_layout_edit_mode)
        for _w in (
            self._layout_combo,
            self._layout_apply_btn,
            self._layout_delete_btn,
            self._layout_save_btn,
            self._layout_export_btn,
            self._layout_import_btn,
            self._layout_reset_btn,
            self._layout_panel_btn,
            self._layout_done_btn,
        ):
            lb.addWidget(_w)
        self._layout_banner.hide()
        root_lay.insertWidget(root_lay.indexOf(self.tab_host), self._layout_banner)

        # Toast banner
        self.toast = NiceToast(self)
        root_lay.addWidget(self.toast)

        # Three-region splitter: Left Panel (Vertical Tabs + Sidebar) | Center Split Workspace | Right Inspector
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        root_lay.addWidget(self.splitter, 1)

        self._left_panel = QWidget()
        left_lay = QVBoxLayout(self._left_panel)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(0)
        self.vertical_tabs = VerticalTabsRail(self._left_panel)
        self.vertical_tabs.hide()
        self.sidebar = NavigationSidebar(core, self._left_panel)
        # Live folder view: watch the open folders so outside changes (and our own
        # paste/move/rename) show up without pressing Refresh.
        self._fs_watcher = QFileSystemWatcher(self)
        self._fs_watcher.directoryChanged.connect(self._on_watched_dir_changed)
        self._fs_refresh_timer = QTimer(self)
        self._fs_refresh_timer.setSingleShot(True)
        self._fs_refresh_timer.setInterval(250)
        self._fs_refresh_timer.timeout.connect(self._refresh_after_fs_change)
        self._fs_watched: set[str] = set()
        QTimer.singleShot(0, self._sync_fs_watcher)
        # A watched folder that is deleted or moved away gives no reliable event, so look now and then.
        self._fs_exist_timer = QTimer(self)
        self._fs_exist_timer.setInterval(2000)
        self._fs_exist_timer.timeout.connect(self._leave_vanished_folders)
        self._fs_exist_timer.start()

        left_lay.addWidget(self.vertical_tabs)
        left_lay.addWidget(self.sidebar, 1)
        self.splitter.addWidget(self._left_panel)

        # Center stack: s-search drawer + dual-pane Split View container
        self._center_box = QFrame()
        self._center_layout = QVBoxLayout(self._center_box)
        self._center_layout.setContentsMargins(0, 0, 0, 0)
        self._center_layout.setSpacing(4)
        self.search_panel = SearchPanel(core, self._center_box)
        self.search_panel.hide()

        self._center_splitter = QSplitter(
            Qt.Orientation.Horizontal if self._split_orientation == "horizontal" else Qt.Orientation.Vertical,
            self._center_box,
        )
        self._primary_pane = SplitPaneWidget(core, "primary", "ACTIVE · PANE 1", self._center_splitter)
        self._secondary_pane: Optional[SplitPaneWidget] = None
        self._center_splitter.addWidget(self._primary_pane)
        self._center_splitter.setStretchFactor(0, 1)
        self._center_splitter.setStretchFactor(1, 1)

        self._center_layout.addWidget(self.search_panel)
        self._web_panel = None  # built lazily, see open_web_address
        self._center_layout.addWidget(self._center_splitter, 1)
        self.splitter.addWidget(self._center_box)

        self.inspector = InspectorSidebar(core, self)
        self.splitter.addWidget(self.inspector)

        lw = int(core.config.get("sidebars.left_width", 220))
        rw = int(core.config.get("sidebars.right_width", 290))
        self.splitter.setSizes([lw, max(450, 1260 - lw - rw), rw])
        self.apply_sidebar_side()
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)

        # Embedded terminal and music bar build on first use; startup only keeps their slots.
        self.terminal_panel: Optional[TerminalPanel] = None
        self.music_bar: Optional[MusicBar] = None

        # Status bar
        self._status_bar = QFrame()
        self._status_bar.setObjectName("StatusBarFrame")
        sb_lay = QHBoxLayout(self._status_bar)
        sb_lay.setContentsMargins(10, 4, 10, 4)
        self._status_left = QLabel("Ready")
        self._status_right = QLabel("")
        self._free_space_text = ""
        self._git_status = None
        self._status_right.setObjectName("SecondaryLabel")
        sb_lay.addWidget(self._status_left, 1)
        sb_lay.addWidget(self._status_right)
        root_lay.addWidget(self._status_bar)

        self._context_builder = ContextMenuBuilder(core, self)
        from nookfm.ui.hover_chrome import HoverChrome

        self._hover_chrome = HoverChrome(self, self._status_bar, lambda: bool(self._core.config.get("design.hover_chrome", False)))

        self._configure_spring_hover()
        self._wire_signals()
        from nookfm.ui.dialog_look import install_dialog_look_filter

        self._dialog_look_filter = install_dialog_look_filter(QApplication.instance(), self._core.config)

        self._bind_shortcuts()
        self._apply_appearance()

        # Restore tabs or open startup path
        if start_path is not None and start_path.is_dir():
            self.open_in_new_tab(start_path)
            self._secondary_session.state.path = start_path
            self._secondary_session.history = NavigationHistory(start_path)
        else:
            saved_tabs, active_idx = core.load_session()
            if saved_tabs:
                for p in saved_tabs:
                    self.open_in_new_tab(p)
                self.tab_bar.setCurrentIndex(active_idx)
            else:
                startup_tabs = core.config.get("general.startup_tabs", []) or []
                valid_startup = [Path(p).expanduser() for p in startup_tabs if Path(p).expanduser().is_dir()]
                if valid_startup:
                    for p in valid_startup:
                        self.open_in_new_tab(p)
                else:
                    default_dir = Path(core.config.get("general.startup_location", str(Path.home()))).expanduser()
                    if not default_dir.is_dir():
                        default_dir = Path.home()
                    self.open_in_new_tab(default_dir)

            split_enabled, split_orient, sec_path, active_pane = core.load_split_state()
            self._split_orientation = normalize_split_orientation(split_orient)
            self._apply_split_orientation_ui()
            if split_enabled:
                init_sec = sec_path or self.current_dir()
                self._secondary_session = _TabSession(
                    path=init_sec,
                    view_mode=str(core.config.get("files.default_view", "grid")),
                )
                self.set_split_enabled(True)
                if active_pane == "secondary":
                    self._set_active_pane("secondary")

        self.toolbar.set_plugin_actions(
            core.plugins.toolbar_actions(),
            lambda: (self.current_dir(), self.file_area().selected_entries()),
        )

        # Coalesced single-shot UI refresh (zero idle wakeups)
        self._ui_timer = QTimer(self)
        self._ui_timer.setSingleShot(True)
        self._ui_timer.setInterval(80)
        self._ui_timer.timeout.connect(self._tick)
        self._refresh_sig.connect(self._start_refresh_timer)
        self._ev_config_sig.connect(self._handle_config_key)
        self._ev_batch_sig.connect(self._flush_config_batch)
        self._deferred_config_keys: dict[str, str] = {}
        self._ev_appearance_sig.connect(lambda: self._apply_appearance(refresh_dir=False))
        self._ev_notify_sig.connect(self.toast.show_message)
        self._git_ready_sig.connect(self._on_git_status)

        self._event_unsubs.append(core.events.subscribe("config.changed", self._on_config_event))
        self._event_unsubs.append(core.events.subscribe("config.batch_end", lambda *_: safe_emit(self, self._ev_batch_sig)))
        self._event_unsubs.append(core.events.subscribe("config.reset", lambda *_: safe_emit(self, self._ev_appearance_sig)))
        self._event_unsubs.append(core.events.subscribe("config.imported", lambda *_: safe_emit(self, self._ev_appearance_sig)))
        self._event_unsubs.append(core.events.subscribe("theme.changed", lambda *_: safe_emit(self, self._ev_appearance_sig)))
        self._event_unsubs.append(core.events.subscribe("ui.notify", self._on_notify))
        self._event_unsubs.append(core.events.subscribe("conversion.completed", lambda *_: self._schedule_refresh()))
        self._event_unsubs.append(core.events.subscribe("batch.completed", lambda *_: self._schedule_refresh()))

    def _ensure_secondary_pane(self) -> SplitPaneWidget:
        """The split-view second pane builds on first use; most windows never split."""
        if self._secondary_pane is None:
            pane = SplitPaneWidget(self._core, "secondary", "PANE 2", self._center_splitter)
            self._secondary_pane = pane
            self._center_splitter.addWidget(pane)
            pane.activated.connect(self._set_active_pane)
            pane.navigate_requested.connect(self._navigate_in_pane)
            pane.files_dropped_on_header.connect(self._on_files_dropped_on_pane_header)
            pane.swap_requested.connect(self.swap_panes)
            pane.sync_other_requested.connect(self.sync_other_pane)
            pane.orientation_toggle_requested.connect(self.toggle_split_orientation)
            pane.close_requested.connect(self._close_split_pane)
            pane.breadcrumbs.set_spring_hover_config(
                lambda: bool(self._core.config.get("files.spring_loaded_enabled", True)),
                lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
            )
            pane.file_area.apply_look(self._core.config)
            pane.apply_look(self._core.config)
            pane.set_show_breadcrumbs(bool(self._core.config.get("appearance.show_breadcrumbs", True)))
            pane.file_area.apply_settings()
            pane.hide()
        return self._secondary_pane

    def _built_panes(self) -> tuple:
        if self._secondary_pane is None:
            return (self._primary_pane,)
        return (self._primary_pane, self._secondary_pane)

    def _ensure_terminal_panel(self) -> TerminalPanel:
        if self.terminal_panel is None:
            panel = TerminalPanel(self._core, self)
            panel.hide()
            panel.closed.connect(lambda: None)
            panel.apply_look(self._core.config)
            root = self.centralWidget().layout()
            root.insertWidget(max(0, root.indexOf(self._status_bar)), panel)
            self.terminal_panel = panel
        return self.terminal_panel

    def _ensure_music_bar(self) -> MusicBar:
        if self.music_bar is None:
            bar = MusicBar(self._core, self)
            bar.hide()
            bar.apply_look(self._core.config)
            root = self.centralWidget().layout()
            root.insertWidget(max(0, root.indexOf(self._status_bar)), bar)
            self.music_bar = bar
        return self.music_bar

    def file_area(self) -> FileAreaWidget:
        return self._active_pane().file_area

    def _active_pane(self) -> SplitPaneWidget:
        if self._split_enabled and self._active_pane_id == "secondary" and self._secondary_pane is not None:
            return self._secondary_pane
        return self._primary_pane

    def _pane_by_id(self, pane_id: str) -> SplitPaneWidget:
        if pane_id == "secondary" and self._secondary_pane is not None:
            return self._secondary_pane
        return self._primary_pane

    def _session_for_pane(self, pane_id: str) -> Optional[_TabSession]:
        if pane_id == "secondary":
            return self._secondary_session
        return self.current_tab()

    def _configure_spring_hover(self) -> None:
        enabled_fn = lambda: bool(self._core.config.get("files.spring_loaded_enabled", True))
        delay_fn = lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650))
        self.toolbar.breadcrumbs.set_spring_hover_config(enabled_fn, delay_fn)
        self.tab_bar.set_spring_hover_config(enabled_fn, delay_fn)
        self.vertical_tabs.set_spring_hover_config(enabled_fn, delay_fn)
        self._primary_pane.breadcrumbs.set_spring_hover_config(enabled_fn, delay_fn)
        if self._secondary_pane is not None:
            self._secondary_pane.breadcrumbs.set_spring_hover_config(enabled_fn, delay_fn)

    def _wire_signals(self) -> None:
        self.toolbar.back_requested.connect(self.go_back)
        self.toolbar.forward_requested.connect(self.go_forward)
        self.toolbar.up_requested.connect(self.go_up)
        self.toolbar.home_requested.connect(lambda: self.navigate_to(Path.home()))
        self.toolbar.refresh_requested.connect(self.refresh)
        self.toolbar.navigate_requested.connect(self.navigate_to)
        self.toolbar.view_mode_changed.connect(self.set_view_mode)
        self.toolbar.split_view_toggled.connect(self.toggle_split_view)
        self.toolbar.toggle_hidden_requested.connect(self.set_show_hidden)
        self.toolbar.toggle_search_requested.connect(self.toggle_search)
        self.toolbar.zoxide_requested.connect(self.open_zoxide_jump)
        self.toolbar.url_requested.connect(self._address_bar_url)
        self.toolbar.convert_requested.connect(lambda: self.open_converter([e.path for e in self.file_area().selected_entries()]))
        self.toolbar.batch_requested.connect(lambda: self.open_batch_actions([e.path for e in self.file_area().selected_entries()]))
        self.toolbar.hotkeys_requested.connect(self.show_shortcuts_overlay)
        self.toolbar.settings_requested.connect(self.open_settings)
        self.toolbar.palette_requested.connect(self.show_command_palette)
        self.toolbar.layout_edit_requested.connect(self.toggle_layout_edit_mode)
        self.toolbar.topbar_order_changed.connect(self._on_topbar_order_changed)
        self.toolbar.toggle_inspector_requested.connect(self._toggle_inspector)
        self.toolbar.files_dropped_on_path.connect(self.handle_files_drop)
        self.toolbar.files_dropped_for_convert.connect(self.open_converter)
        self.toolbar.files_dropped_for_batch.connect(lambda srcs: self.open_batch_actions(srcs))

        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_bar.tabCloseRequested.connect(self._close_tab)
        self.tab_bar.tabMoved.connect(self._on_tab_moved)
        self.tab_bar.new_tab_requested.connect(lambda: self.open_in_new_tab(self.current_dir()))
        self.tab_bar.duplicate_tab_requested.connect(self._duplicate_tab)
        self.tab_bar.close_tab_requested.connect(self._close_tab)
        self.tab_bar.close_other_tabs_requested.connect(self._close_other_tabs)
        self.tab_bar.reopen_closed_requested.connect(self._reopen_closed_tab)
        self.tab_bar.pin_tab_toggled.connect(self._toggle_pin_tab)
        self.tab_bar.copy_tab_path_requested.connect(
            lambda idx: 0 <= idx < len(self._tabs_data) and self._core.clipboard.copy_text(str(self._tabs_data[idx].state.path))
        )
        self.tab_bar.files_dropped_on_tab.connect(self._on_drop_on_tab)

        self.vertical_tabs.tab_selected.connect(self.tab_bar.setCurrentIndex)
        self.vertical_tabs.tab_selected.connect(lambda _i: self.show_files_view())
        self.vertical_tabs.web_tab_selected.connect(self._on_web_rail_selected)
        self.vertical_tabs.web_tab_close_requested.connect(self._on_web_rail_close)
        self.tab_bar.tabBarClicked.connect(lambda _i: self.show_files_view())
        self.vertical_tabs.new_tab_requested.connect(lambda: self.open_in_new_tab(self.current_dir()))
        self.vertical_tabs.duplicate_tab_requested.connect(self._duplicate_tab)
        self.vertical_tabs.close_tab_requested.connect(self._close_tab)
        self.vertical_tabs.close_other_tabs_requested.connect(self._close_other_tabs)
        self.vertical_tabs.reopen_closed_requested.connect(self._reopen_closed_tab)
        self.vertical_tabs.pin_tab_toggled.connect(self._toggle_pin_tab)
        self.vertical_tabs.copy_tab_path_requested.connect(
            lambda idx: 0 <= idx < len(self._tabs_data) and self._core.clipboard.copy_text(str(self._tabs_data[idx].state.path))
        )
        self.vertical_tabs.files_dropped_on_tab.connect(self._on_drop_on_tab)

        self.sidebar.navigate_requested.connect(self.navigate_to)
        self.sidebar.command_requested.connect(self.run_custom_shortcut_command)
        self.sidebar.open_special_requested.connect(self.open_special_view)
        self.sidebar.status_message.connect(self.toast.show_message)
        self.sidebar.files_dropped_on_dir.connect(self.handle_files_drop)
        self.sidebar.files_dropped_on_trash.connect(self.trash_paths)

        for pane in self._built_panes():
            pane.activated.connect(self._set_active_pane)
            pane.navigate_requested.connect(self._navigate_in_pane)
            pane.files_dropped_on_header.connect(self._on_files_dropped_on_pane_header)
            pane.swap_requested.connect(self.swap_panes)
            pane.sync_other_requested.connect(self.sync_other_pane)
            pane.orientation_toggle_requested.connect(self.toggle_split_orientation)
            pane.close_requested.connect(self._close_split_pane)

            fa = pane.file_area
            pid = pane.pane_id
            fa.selection_changed.connect(lambda entries, p=pid: self._on_pane_selection_changed(p, entries))
            fa.entry_activated.connect(lambda entry, p=pid: self._open_entry_in_pane(p, entry))
            fa.navigate_requested.connect(lambda target, p=pid: self._navigate_in_pane(p, target))
            fa.context_menu_requested.connect(lambda pos, entries, p=pid: self._open_pane_context_menu(p, pos, entries))
            fa.sort_requested.connect(self._on_sort_requested)
            fa.files_dropped.connect(self.handle_files_drop)
            fa.trash_restore_requested.connect(lambda items, p=pid: self._restore_trash_items(items, p))
            fa.trash_delete_requested.connect(lambda items, p=pid: self._delete_trash_items(items, p))
            fa.trash_empty_requested.connect(lambda p=pid: self._empty_trash(p))
            fa.rename_committed.connect(self._on_inline_rename_done)
            fa.rename_failed.connect(lambda msg: self.toast.show_message(msg, "error"))

        self.inspector.open_requested.connect(self._open_path)
        self.inspector.open_link_external_requested.connect(self.open_link_external)
        self.inspector.copy_requested.connect(self.copy_paths)
        self.inspector.cut_requested.connect(self.cut_paths)
        self.inspector.delete_requested.connect(self.trash_paths)
        self.inspector.convert_requested.connect(self.open_converter)
        self.inspector.properties_requested.connect(self._show_properties_for_path)
        self.inspector.builtin_action_requested.connect(self._run_overview_builtin_action)
        self.inspector.custom_command_requested.connect(self._run_overview_custom_command)
        self.inspector.custom_action_requested.connect(self._run_overview_custom_action)
        self.inspector.navigate_requested.connect(self.navigate_to)

        self.search_panel.open_result_requested.connect(self._reveal_search_result)
        self.search_panel.url_requested.connect(self.open_web_address)
        self.search_panel.reveal_requested.connect(self._reveal_search_result)
        self.search_panel.convert_requested.connect(self.open_converter)
        self.search_panel.batch_requested.connect(lambda srcs: self.open_batch_actions(srcs))

    def _bind_shortcuts(self) -> None:
        bindings = {
            "new_window": lambda: self.open_new_window(self.current_dir()),
            "new_tab": lambda: self.open_in_new_tab(self.current_dir()),
            "close_tab": lambda: self._close_tab(self.tab_bar.currentIndex()),
            "focus_location": self._focus_location_with_reveal,
            "search": self.toggle_search,
            "search_alt": self.toggle_search,
            "toggle_hidden": self.toggle_hidden,
            "copy": lambda: self.copy_entries(self.file_area().selected_entries()),
            "cut": lambda: self.cut_entries(self.file_area().selected_entries()),
            "paste": self.paste_into_current,
            "undo": self.undo_last,
            "select_all": self.select_all,
            "select_pattern": self.select_by_pattern,
            "refresh": self.refresh,
            "refresh_alt": self.refresh,
            "back": self.go_back,
            "forward": self.go_forward,
            "up": self.go_up,
            "new_folder": lambda: self.create_new_folder(),
            "rename": self.rename_selection,
            "trash": lambda: self.trash_entries(self.file_area().selected_entries()),
            "permanent_delete": lambda: self.delete_entries(self.file_area().selected_entries()),
            "properties": lambda: self.file_area().selected_entries() and self.show_properties(self.file_area().selected_entries()[0]),
            "quick_preview": self.preview_selection,
            "quick_filter": lambda: self.file_area().toggle_filter_bar(),
            "zoxide_jump": self.open_zoxide_jump,
            "open_terminal": lambda: self.open_terminal(self.current_dir()),
            "open_converter": lambda: self.open_converter([e.path for e in self.file_area().selected_entries()]),
            "batch_actions": lambda: self.open_batch_actions([e.path for e in self.file_area().selected_entries()]),
            "toggle_split": self.toggle_split_view,
            "toggle_split_alt": self.toggle_split_view,
            "toggle_inspector": self._toggle_inspector,
            "switch_pane": self.switch_active_pane,
            "swap_panes": self.swap_panes,
            "open_settings": self.open_settings,
            "shortcut_overlay": self.show_shortcuts_overlay,
            "command_palette": self.show_command_palette,
            "layout_editor": self.toggle_layout_edit_mode,
            "toggle_web": self.toggle_web_view,
            "toggle_terminal": self.toggle_terminal_panel,
            "git_manager": self.open_git_manager,
            "connect_server": self.connect_to_server,
            "git_repos": self.open_repo_list,
        }
        if self._shortcut_manager is None:
            GlobalShortcutManager, _ = create_global_shortcut_manager_qt()
            self._shortcut_manager = GlobalShortcutManager(self, self._core, bindings)
        self._shortcut_manager.update_actions(bindings)

    def toggle_terminal_panel(self) -> None:
        """Ctrl+`: the shell appears in the folder you are looking at."""
        if self.terminal_panel is not None and not self.terminal_panel.isHidden():
            self.terminal_panel.close_panel()
            return
        if not bool(self._core.config.get("terminal.panel", True)):
            self.toast.show_message("The terminal panel is switched off in Settings", "warning")
            return
        terminal = self._ensure_terminal_panel()
        terminal.apply_settings()
        terminal.show()
        terminal.open_in(self.current_dir())

    def open_repo_list(self) -> None:
        """Ctrl+Shift+R: every repository by name, plus clone from a URL."""
        from nookfm.ui.dialogs.repo_list import RepoListDialog

        dialog = RepoListDialog(self._core, self.current_dir(), self)
        if dialog.exec() == dialog.DialogCode.Accepted and dialog.opened_path is not None:
            self.navigate_to(Path(dialog.opened_path))
            self._refresh_git(self.current_dir())

    def connect_to_server(self) -> None:
        """Ctrl+Shift+N: open an SFTP or SMB server as an ordinary folder."""
        from nookfm.ui.dialogs.network import NetworkDialog

        dialog = NetworkDialog(self._core, self)
        if dialog.exec() == dialog.DialogCode.Accepted and dialog.opened_path is not None:
            self.navigate_to(Path(dialog.opened_path))
            self.toast.show_message(f"Connected: {dialog.opened_path}")

    def open_git_manager(self) -> None:
        """Ctrl+Shift+G: changes, history and branches for the repository here."""
        from nookfm.git.status import git_available
        from nookfm.ui.dialogs.git_manager import GitManagerDialog

        if not git_available():
            self.toast.show_message("git is not installed, so there is nothing to manage", "warning")
            return
        dialog = GitManagerDialog(self._core, self.current_dir(), self)
        dialog.repository_changed.connect(lambda path: self._refresh_git(path))
        dialog.exec()
        self._refresh_git(self.current_dir())

    def run_shortcut_action(self, action_id: str) -> bool:
        """Run a bound action by id, for the command palette and tests."""
        manager = self._shortcut_manager
        if manager is None:
            return False
        trigger = getattr(manager, "trigger", None)
        if callable(trigger):
            return bool(trigger(action_id))
        return False

    def open_settings_page(self, title: str) -> None:
        """Open Settings straight on one page."""
        from nookfm.settings.window import SettingsWindow

        dlg = SettingsWindow(self._core, self)
        select = getattr(dlg, "select_page", None)
        if callable(select):
            try:
                select(title)
            except Exception:
                pass
        dlg.exec()
        try:
            from nookfm.ui.icons import apply_from_config

            apply_from_config(self._core.config)
            self.apply_sidebar_side()
            self.sidebar.rebuild()
        except Exception:
            pass

    def show_command_palette(self) -> None:
        """Ctrl+K: every action, setting and view in one searchable box."""
        from nookfm.ui.command_palette import CommandPalette, window_commands

        palette = CommandPalette(self._core, self)
        palette.set_commands(window_commands(self))
        geo = self.geometry()
        palette.move(geo.center().x() - palette.width() // 2, geo.top() + max(60, geo.height() // 6))
        palette.input.setFocus()
        palette.exec()

    def open_shortcut_manager(self) -> None:
        """Edit key bindings, then rebind the window straight away."""
        from nookfm.ui.dialogs.shortcut_manager import ShortcutManagerDialog

        dialog = ShortcutManagerDialog(self._core, self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            manager = self._shortcut_manager
            if manager is not None:
                try:
                    manager.rebind()
                except Exception:
                    pass
            self.toast.show_message("Keyboard shortcuts updated")

    def show_shortcuts_overlay(self) -> None:
        if self._shortcut_manager is not None:
            self._shortcut_manager.toggle_overlay()

    def _focus_location_with_reveal(self) -> None:
        self._reveal_zen_chrome()
        self.toolbar.focus_location_edit()

    def _reveal_zen_chrome(self) -> None:
        self._zen_hide_timer.stop()
        if not self._zen_chrome_revealed:
            self._zen_chrome_revealed = True
            self._apply_layout_and_chrome()

    def _maybe_hide_zen_chrome(self) -> None:
        spec = resolve_layout(str(self._core.config.get("appearance.layout", "classic")))
        if not spec.auto_hide_chrome:
            return
        if self.toolbar.location_edit.hasFocus() or self.toolbar.underMouse() or self.tab_host.underMouse():
            return
        self._zen_chrome_revealed = False
        self._apply_layout_and_chrome()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if not getattr(self, "_launch_focus_applied", False):
            self._launch_focus_applied = True
            # Thunar puts the cursor in the file list on launch; typing and the
            # arrow keys should work without clicking first.
            QTimer.singleShot(0, self.file_area().focus_view)
        self._sync_fs_watcher()

    def eventFilter(self, watched, event) -> bool:
        etype = event.type()
        trigger = getattr(self, "_zen_top_trigger", None)
        toolbar = getattr(self, "toolbar", None)
        tab_host = getattr(self, "tab_host", None)
        if trigger is not None and watched is trigger and etype in (QEvent.Type.Enter, QEvent.Type.MouseMove, QEvent.Type.DragEnter):
            self._reveal_zen_chrome()
        elif (toolbar is not None and watched is toolbar) or (tab_host is not None and watched is tab_host):
            if etype == QEvent.Type.Enter:
                self._zen_hide_timer.stop()
            elif etype == QEvent.Type.Leave:
                spec = resolve_layout(str(self._core.config.get("appearance.layout", "classic")))
                if spec.auto_hide_chrome:
                    self._zen_hide_timer.start()
        return super().eventFilter(watched, event)

    def _apply_statusbar_look(self) -> None:
        """The status bar takes its look from the registry like every other part."""
        from nookfm.design.parts import atlas_qss_for, part_style, set_style_if_changed

        if part_style(self._core.config, "statusbar") == "atlas":
            self._status_bar.setObjectName("StatusBar")
            set_style_if_changed(self._status_bar, atlas_qss_for(self._core.config, "statusbar"))
        else:
            self._status_bar.setObjectName("StatusBarFrame")
            set_style_if_changed(self._status_bar, "")
        style = self._status_bar.style()
        style.unpolish(self._status_bar)
        style.polish(self._status_bar)

    # ---- layout editor --------------------------------------------------
    def toggle_layout_edit_mode(self) -> None:
        """Ctrl+Shift+E: outline the movable parts and open the layout banner."""
        self._layout_edit_active = not self._layout_edit_active
        self.toolbar.btn_layout_edit.setChecked(self._layout_edit_active)
        self._layout_banner.setVisible(self._layout_edit_active)
        self.toolbar.set_layout_editing(self._layout_edit_active)
        self.sidebar.set_layout_editing(self._layout_edit_active)
        for region in (self.toolbar, self._left_panel, self._center_box, self.inspector, self._status_bar):
            region.setProperty("layoutEdit", self._layout_edit_active)
            style = region.style()
            style.unpolish(region)
            style.polish(region)
        if self._layout_edit_active:
            self._refresh_layout_combo()
        self._apply_layout_edit_chrome()

    def _apply_layout_edit_chrome(self) -> None:
        if not self._layout_edit_active:
            self.setStyleSheet("")
            return
        from nookfm.design.parts import ATLAS_COLORS, ATLAS_COLORS_DARK, theme_is_dark

        colors = ATLAS_COLORS_DARK if theme_is_dark(self._core.config) else ATLAS_COLORS
        self.setStyleSheet(f"""
        QWidget[layoutEdit="true"] {{ border: 1px dashed {colors['accent']}; }}
        QFrame#LayoutBanner {{ background: {colors['surface']}; border-bottom: 1px solid {colors['hairline']}; }}
        QFrame#LayoutBanner QLabel {{ color: {colors['secondary']}; background: transparent; }}
        QFrame#LayoutBanner QPushButton {{
            padding: 4px 10px; border-radius: 6px; background: transparent;
            border: none; color: {colors['text']};
        }}
        QFrame#LayoutBanner QPushButton:hover {{ background: {colors['hover']}; }}
        QFrame#LayoutBanner QPushButton#PrimaryButton {{
            background: {colors['accent']}; color: #ffffff; font-weight: 600;
        }}
        QFrame#LayoutBanner QComboBox {{
            background: {colors['window']}; border: 1px solid {colors['hairline']};
            border-radius: 6px; padding: 3px 8px; color: {colors['text']};
        }}
        """)

    def _refresh_layout_combo(self) -> None:
        from nookfm.ui.layout_editor import layout_names

        self._layout_combo.clear()
        names = layout_names(self._core.config)
        self._layout_combo.addItems(names)
        has = bool(names)
        self._layout_apply_btn.setEnabled(has)
        self._layout_delete_btn.setEnabled(has)

    def _after_layout_applied(self, count: int) -> None:
        self.apply_sidebar_side()
        self._apply_layout_and_chrome()
        self._refresh_layout_combo()

    def _on_topbar_order_changed(self, order: list) -> None:
        self._core.config.set("appearance.topbar_order", [str(k) for k in order])

    def _apply_selected_layout(self) -> None:
        from nookfm.ui.layout_editor import apply_named_layout

        name = self._layout_combo.currentText().strip()
        if not name:
            return
        count = apply_named_layout(self._core.config, name)
        if count:
            self._after_layout_applied(count)
            self.toast.show_message(f"Layout applied: {name}", "success")
        else:
            self.toast.show_message("No such layout", "warning")

    def _delete_selected_layout(self) -> None:
        from nookfm.ui.layout_editor import delete_layout

        name = self._layout_combo.currentText().strip()
        if name and delete_layout(self._core.config, name):
            self._refresh_layout_combo()
            self.toast.show_message(f"Layout deleted: {name}", "info")

    def _save_current_layout(self) -> None:
        from nookfm.ui.layout_editor import capture_layout, save_layout

        name, ok = QInputDialog.getText(self, "Save layout", "Name for this arrangement:")
        name = (name or "").strip()
        if not ok or not name:
            return
        if save_layout(self._core.config, name, capture_layout(self._core.config)):
            self._refresh_layout_combo()
            self._layout_combo.setCurrentText(name)
            self.toast.show_message(f"Layout saved: {name}", "success")

    def _export_current_layout(self) -> None:
        from nookfm.ui.layout_editor import capture_layout, export_layout

        target, _f = QFileDialog.getSaveFileName(self, "Export layout", str(Path.home() / "nookfm-layout.json"), "NookFM layout (*.json)")
        if not target:
            return
        if export_layout(capture_layout(self._core.config), Path(target)):
            self.toast.show_message(f"Layout exported: {Path(target).name}", "success")
        else:
            self.toast.show_message("Nothing to export", "warning")

    def _import_layout(self) -> None:
        from nookfm.ui.layout_editor import import_layout, save_layout, apply_layout

        source, _f = QFileDialog.getOpenFileName(self, "Import layout", str(Path.home()), "NookFM layout (*.json)")
        if not source:
            return
        try:
            snapshot = import_layout(Path(source))
        except ValueError:
            self.toast.show_message("That file is not a NookFM layout", "warning")
            return
        stem = Path(source).stem.replace("_", " ").replace("-", " ").strip() or "Imported layout"
        save_layout(self._core.config, stem, snapshot)
        count = apply_layout(self._core.config, snapshot)
        self._after_layout_applied(count)
        self.toast.show_message(f"Layout imported and applied: {stem}", "success")

    def _reset_layout(self) -> None:
        from nookfm.ui.layout_editor import apply_layout, default_layout

        count = apply_layout(self._core.config, default_layout())
        self._after_layout_applied(count)
        self.toast.show_message("Layout reset to default", "info")

    def _apply_layout_and_chrome(self) -> None:
        spec = resolve_layout(str(self._core.config.get("appearance.layout", "classic")))
        elements = dict(DEFAULT_TOPBAR_ELEMENTS)
        saved_els = self._core.config.get("appearance.topbar_elements", {})
        if isinstance(saved_els, dict):
            elements.update(saved_els)

        show_toolbar_cfg = bool(self._core.config.get("appearance.show_toolbar", True))
        show_breadcrumbs = bool(self._core.config.get("appearance.show_breadcrumbs", True))
        auto_collapse_single = bool(self._core.config.get("appearance.auto_collapse_single_tab", True))
        collapse_delay = int(self._core.config.get("appearance.single_tab_collapse_delay_ms", 220))

        self.toolbar.apply_appearance_config(
            elements,
            show_breadcrumbs=show_breadcrumbs,
            compact=spec.compact_toolbar,
        )
        self.toolbar.apply_look(self._core.config)
        saved_order = self._core.config.get("appearance.topbar_order", [])
        if isinstance(saved_order, list) and saved_order:
            self.toolbar.apply_order([str(k) for k in saved_order])
        self.sidebar.apply_look(self._core.config)
        self._primary_pane.file_area.apply_look(self._core.config)
        self._primary_pane.apply_look(self._core.config)
        if self._secondary_pane is not None:
            self._secondary_pane.file_area.apply_look(self._core.config)
            self._secondary_pane.apply_look(self._core.config)
        self.inspector.apply_look(self._core.config)
        self._apply_web_look()
        self._apply_statusbar_look()
        if self.music_bar is not None:
            self.music_bar.apply_look(self._core.config)
        if self.terminal_panel is not None:
            self.terminal_panel.apply_look(self._core.config)
        self._apply_rail_layout()
        self.toolbar.set_split_active(self._split_enabled)
        self._primary_pane.set_show_breadcrumbs(show_breadcrumbs)
        if self._secondary_pane is not None:
            self._secondary_pane.set_show_breadcrumbs(show_breadcrumbs)
        self.tab_host.set_auto_collapse(auto_collapse_single, collapse_delay)
        self.vertical_tabs.set_auto_collapse(auto_collapse_single, collapse_delay)

        # Top chrome visibility respects Zen Compact auto-hide when active
        hide_for_zen_compact = spec.auto_hide_chrome and not self._zen_chrome_revealed
        toolbar_visible = show_toolbar_cfg and not hide_for_zen_compact
        if not toolbar_visible:
            clear_focus_safely(self.toolbar)
        self._zen_top_trigger.setVisible(show_toolbar_cfg and hide_for_zen_compact)
        self.toolbar.setVisible(toolbar_visible)
        self.tab_host.set_layout_visible((not spec.uses_vertical_tabs) and (not hide_for_zen_compact))

        left_vis = bool(self._core.config.get("sidebars.left_visible", True))
        self.vertical_tabs.setVisible(spec.uses_vertical_tabs)
        self.sidebar.setVisible(left_vis)
        self._left_panel.setVisible(left_vis or spec.uses_vertical_tabs)

        insp_vis = bool(self._core.config.get("sidebars.right_visible", True))
        self.inspector.setVisible(insp_vis)
        self.toolbar.btn_inspector.setChecked(insp_vis)
        self._status_bar.setVisible(bool(self._core.config.get("appearance.show_statusbar", True)))
        bar = getattr(self, "music_bar", None)
        if bar is not None:
            bar.apply_settings()
            if not bool(self._core.config.get("player.music_bar", True)):
                bar.hide()
            elif bar.current_path() is not None:
                bar.show()

        if spec.framed_canvas:
            self._root_layout.setContentsMargins(6, 4, 6, 6)
            self._center_box.setObjectName("ZenCanvasFrame")
            self._center_layout.setContentsMargins(6, 6, 6, 6)
        else:
            self._root_layout.setContentsMargins(0, 0, 0, 0)
            self._center_box.setObjectName("")
            self._center_layout.setContentsMargins(0, 0, 0, 0)
        # Re-polish center box only when switching between framed/classic
        if self._framed_canvas_active != spec.framed_canvas:
            self._framed_canvas_active = spec.framed_canvas
            try:
                self._center_box.style().unpolish(self._center_box)
                self._center_box.style().polish(self._center_box)
            except Exception:
                pass

    def _apply_rail_layout(self) -> None:
        """Compact Rail options: address bar at the bottom, and a narrow icons-only left sidebar."""
        cfg = self._core.config
        bottom = str(cfg.get("appearance.address_bar_position", "top")) == "bottom"
        root = self._root_layout
        idx = root.indexOf(self.toolbar)
        if bottom:
            want = root.indexOf(self._status_bar)
            if idx != want - 1:
                root.removeWidget(self.toolbar)
                root.insertWidget(max(0, root.indexOf(self._status_bar)), self.toolbar)
        elif idx != 1:
            root.removeWidget(self.toolbar)
            root.insertWidget(1, self.toolbar)
        rail = bool(cfg.get("sidebars.icons_only", False))
        if rail:
            from nookfm.ui.navigation_sidebar import rail_width

            self._left_panel.setFixedWidth(rail_width(cfg))
        else:
            self._left_panel.setMinimumWidth(0)
            self._left_panel.setMaximumWidth(16777215)

    def _apply_appearance(self, *, refresh_dir: bool = False) -> None:
        if not is_qt_valid(self):
            return
        qapp = QApplication.instance()
        if qapp is not None:
            self._core.themes.apply_to_app(qapp)
        self._apply_layout_and_chrome()
        self.toolbar.btn_hidden.setChecked(bool(self._core.config.get("files.show_hidden", False)))
        self._primary_pane.file_area.apply_settings()
        if self._secondary_pane is not None:
            self._secondary_pane.file_area.apply_settings()
        if refresh_dir:
            self.refresh()

    def _on_config_event(self, _ev, payload) -> None:
        key = str(payload.get("key", "")) if isinstance(payload, dict) else ""
        if key:
            safe_emit(self, self._ev_config_sig, key)

    @staticmethod
    def _config_key_group(key: str) -> str:
        """Keys that trigger the same heavy restyle share a group, so a batch runs it once."""
        if key == "appearance.split_orientation":
            return key
        if key == "appearance.address_bar_position":
            return "sidebars.icons_only"
        if key.startswith("appearance."):
            return "appearance.*"
        if key.startswith("files."):
            return "files.*"
        if key.startswith("inspector."):
            return "inspector.*"
        if key.startswith("shortcuts"):
            return "shortcuts"
        return key

    def _flush_config_batch(self) -> None:
        """Run each deferred restyle once after a batch of settings changes."""
        pending, self._deferred_config_keys = self._deferred_config_keys, {}
        if not is_qt_valid(self):
            return
        for key in pending.values():
            self._handle_config_key(key)

    def _handle_config_key(self, key: str) -> None:
        if not is_qt_valid(self):
            return
        if self._core.config.batching:
            self._deferred_config_keys.setdefault(self._config_key_group(key), key)
            return
        if key == "design.hover_chrome":
            self._hover_chrome.apply()
        elif key == "browser.block_autoplay":
            if getattr(self, "_web_panel", None) is not None:
                self._web_panel.set_block_autoplay(bool(self._core.config.get("browser.block_autoplay", True)))
        elif key in ("sidebars.left_visible", "sidebars.right_visible"):
            self._apply_layout_and_chrome()
        elif key == "appearance.split_orientation":
            self.set_split_orientation(str(self._core.config.get("appearance.split_orientation", "horizontal")))
        elif key == "sidebars.density":
            self.sidebar.apply_look(self._core.config)
        elif key.startswith("inspector."):
            self.inspector.apply_panel_layout()
        elif key in ("sidebars.icons_only", "sidebars.rail_width", "sidebars.rail_icon_size", "appearance.address_bar_position"):
            self._apply_layout_and_chrome()
        elif key.startswith("sidebars."):
            return
        elif key.startswith("appearance."):
            self._apply_appearance(refresh_dir=False)
        elif key == "general.click_mode":
            self._primary_pane.file_area.apply_settings()
            if self._secondary_pane is not None:
                self._secondary_pane.file_area.apply_settings()
        elif key.startswith("files."):
            self._primary_pane.file_area.apply_settings()
            if self._secondary_pane is not None:
                self._secondary_pane.file_area.apply_settings()
            self.refresh()
        elif key.startswith("shortcuts"):
            self._bind_shortcuts()

    def _on_notify(self, _ev, payload) -> None:
        if isinstance(payload, dict):
            safe_emit(
                self,
                self._ev_notify_sig,
                str(payload.get("message", "")),
                str(payload.get("level", "info")),
            )

    def _schedule_refresh(self) -> None:
        if not is_qt_valid(self):
            return
        self._pending_refresh = True
        safe_emit(self, self._refresh_sig)

    def _start_refresh_timer(self) -> None:
        if is_qt_valid(self) and not self._ui_timer.isActive():
            self._ui_timer.start()

    def _tick(self) -> None:
        if self._pending_refresh:
            self._pending_refresh = False
            self.refresh()

    # --- Navigation, Tabs & Unified Split View ---
    def current_tab(self) -> Optional[_TabSession]:
        idx = self.tab_bar.currentIndex()
        if 0 <= idx < len(self._tabs_data):
            return self._tabs_data[idx]
        return None

    def current_dir(self) -> Path:
        sess = self._session_for_pane(self._active_pane_id) if self._split_enabled else self.current_tab()
        return sess.state.path if sess else Path.home()

    def _other_pane_id(self, pane_id: Optional[str] = None) -> str:
        cur = pane_id or self._active_pane_id
        return "secondary" if cur == "primary" else "primary"

    def _other_pane_dir(self, pane_id: Optional[str] = None) -> Optional[Path]:
        if not self._split_enabled:
            return None
        other_sess = self._session_for_pane(self._other_pane_id(pane_id))
        if other_sess is None or other_sess.special:
            return None
        return other_sess.state.path

    def _sync_tab_views(self) -> None:
        self.vertical_tabs.set_tabs([t.state for t in self._tabs_data], self.tab_bar.currentIndex())
        self.tab_host.sync_collapse_state()

    def _sync_primary_tab_label(self, tab: _TabSession) -> None:
        idx = self.tab_bar.currentIndex()
        if 0 <= idx < self.tab_bar.count():
            label = tab.state.path.name or "/"
            self.tab_bar.setTabText(idx, f"{glyph('pin')} {label}" if tab.state.pinned else label)
            self.tab_bar.setTabToolTip(idx, str(tab.state.path))
        self._sync_tab_views()

    def _sync_toolbar_to_active_pane(self) -> None:
        pane = self._active_pane()
        sess = self._session_for_pane(pane.pane_id)
        if sess is None:
            return
        self.toolbar.set_view_mode(sess.state.view_mode)
        self.toolbar.set_nav_state(
            sess.history.can_back(),
            sess.history.can_forward(),
            sess.state.path.parent != sess.state.path,
        )
        special_lbl = {"trash": "Trash", "recent": "Recent Files", "home": "Start Page"}.get(sess.special)
        self.toolbar.set_path(sess.state.path, special_lbl)
        try:
            self.sidebar.mark_current(sess.state.path, sess.special or "")
        except Exception:
            pass
        self.search_panel.set_context_dirs(sess.state.path)
        self._on_pane_selection_changed(pane.pane_id, pane.file_area.selected_entries())

    def _set_active_pane(self, pane_id: str) -> None:
        target = "secondary" if (self._split_enabled and pane_id == "secondary") else "primary"
        self._primary_pane.set_active(target == "primary")
        if self._secondary_pane is not None:
            self._secondary_pane.set_active(target == "secondary")
        if self._active_pane_id != target:
            self._active_pane_id = target
            self._sync_toolbar_to_active_pane()

    def toggle_split_view(self) -> None:
        self.set_split_enabled(not self._split_enabled)

    def set_split_enabled(self, enabled: bool) -> None:
        want = bool(enabled)
        if want == self._split_enabled:
            return
        self._split_enabled = want
        self.toolbar.set_split_active(want)
        if want:
            if not self._secondary_session.state.path.is_dir():
                cur = self.current_dir()
                self._secondary_session = _TabSession(
                    path=cur,
                    view_mode=str(self._core.config.get("files.default_view", "grid")),
                )
            elif self._secondary_session.state.path == Path.home() and self.current_dir() != Path.home():
                # Default secondary pane starts at primary directory when first opened fresh
                if not self._secondary_session.history.can_back() and not self._secondary_session.history.can_forward():
                    cur = self.current_dir()
                    self._secondary_session.state.path = cur
                    self._secondary_session.history = NavigationHistory(cur)

            self._apply_split_orientation_ui()
            secondary = self._ensure_secondary_pane()
            self._primary_pane.set_header_visible(True)
            secondary.set_header_visible(True)
            secondary.show()
            total = self._center_splitter.width() if self._split_orientation == "horizontal" else self._center_splitter.height()
            half = max(200, total // 2)
            self._center_splitter.setSizes([half, half])
            self._load_pane("secondary", self._secondary_session)
            self._set_active_pane(self._active_pane_id)
        else:
            if self._secondary_pane is not None:
                self._secondary_pane.hide()
                self._secondary_pane.set_header_visible(False)
            self._primary_pane.set_header_visible(False)
            self._set_active_pane("primary")
            tab = self.current_tab()
            if tab is not None:
                self._load_pane("primary", tab)

    def _close_split_pane(self, pane_id: str) -> None:
        if not self._split_enabled:
            return
        if pane_id == "primary":
            # Keep the remaining (secondary) pane in primary view before closing secondary slot
            tab = self.current_tab()
            if tab is not None:
                tab.state.path = self._secondary_session.state.path
                tab.state.view_mode = self._secondary_session.state.view_mode
                tab.special = self._secondary_session.special
                tab.history = self._secondary_session.history
                self._sync_primary_tab_label(tab)
        self.set_split_enabled(False)

    def _apply_split_orientation_ui(self) -> None:
        orient = normalize_split_orientation(self._split_orientation)
        qt_orient = Qt.Orientation.Horizontal if orient == "horizontal" else Qt.Orientation.Vertical
        if self._center_splitter.orientation() != qt_orient:
            self._center_splitter.setOrientation(qt_orient)
        self._primary_pane.set_orientation_icon(orient)
        if self._secondary_pane is not None:
            self._secondary_pane.set_orientation_icon(orient)

    def toggle_split_orientation(self) -> None:
        new_orient = "vertical" if self._split_orientation == "horizontal" else "horizontal"
        self.set_split_orientation(new_orient)
        self._core.config.set("appearance.split_orientation", new_orient)

    def set_split_orientation(self, orientation: str) -> None:
        self._split_orientation = normalize_split_orientation(orientation)
        self._apply_split_orientation_ui()

    def switch_active_pane(self) -> None:
        if not self._split_enabled:
            return
        self._set_active_pane(self._other_pane_id())

    def swap_panes(self) -> None:
        if not self._split_enabled:
            return
        tab = self.current_tab()
        if tab is None:
            return
        sec = self._secondary_session
        tab.state.path, sec.state.path = sec.state.path, tab.state.path
        tab.state.view_mode, sec.state.view_mode = sec.state.view_mode, tab.state.view_mode
        tab.special, sec.special = sec.special, tab.special
        tab.history, sec.history = sec.history, tab.history
        self._sync_primary_tab_label(tab)
        self._load_pane("primary", tab)
        self._load_pane("secondary", sec)
        self._sync_toolbar_to_active_pane()

    def sync_other_pane(self, source_pane_id: Optional[str] = None) -> None:
        if not self._split_enabled:
            return
        src = source_pane_id or self._active_pane_id
        src_sess = self._session_for_pane(src)
        if src_sess is None:
            return
        other = self._other_pane_id(src)
        self._navigate_in_pane(other, src_sess.state.path)

    def open_in_other_pane(self, path: Path) -> None:
        target_dir = path if path.is_dir() else path.parent
        if not target_dir.is_dir():
            return
        if not self._split_enabled:
            self._secondary_session = _TabSession(
                path=target_dir,
                view_mode=str(self._core.config.get("files.default_view", "grid")),
            )
            self.set_split_enabled(True)
            return
        other = self._other_pane_id()
        self._navigate_in_pane(other, target_dir)

    def copy_to_other_pane(self, entries: list[FileEntry]) -> None:
        dest = self._other_pane_dir()
        if not entries or dest is None:
            return
        self.handle_files_drop([e.path for e in entries], dest, mode="copy")

    def move_to_other_pane(self, entries: list[FileEntry]) -> None:
        dest = self._other_pane_dir()
        if not entries or dest is None:
            return
        self.handle_files_drop([e.path for e in entries], dest, mode="move")

    def open_in_new_tab(self, path: Path) -> None:
        view_mode = str(self._core.config.get("files.default_view", "grid"))
        sess = _TabSession(path=path, view_mode=view_mode)
        self._tabs_data.append(sess)
        idx = self.tab_bar.addTab(path.name or "/")
        self.tab_bar.setTabToolTip(idx, str(path))
        self.tab_bar.setCurrentIndex(idx)
        self._sync_tab_views()
        self._load_pane("primary", sess)

    def _duplicate_tab(self, idx: int) -> None:
        if 0 <= idx < len(self._tabs_data):
            self.open_in_new_tab(self._tabs_data[idx].state.path)

    def _close_tab(self, idx: int) -> None:
        if not (0 <= idx < len(self._tabs_data)):
            return
        if self._tabs_data[idx].state.pinned:
            self.toast.show_message("Unpin this tab before closing it.", "info")
            return
        if should_close_window_on_last_tab(len(self._tabs_data), self._tabs_data[idx].state.pinned):
            self.close()
            return
        closed = self._tabs_data.pop(idx)
        self._closed_tabs.append(closed.state.path)
        self.tab_bar.removeTab(idx)
        self._sync_tab_views()

    def _close_other_tabs(self, keep_idx: int) -> None:
        for i in reversed(range(len(self._tabs_data))):
            if i != keep_idx and not self._tabs_data[i].state.pinned and len(self._tabs_data) > 1:
                self._close_tab(i)

    def _reopen_closed_tab(self) -> None:
        if self._closed_tabs:
            self.open_in_new_tab(self._closed_tabs.pop())

    def _toggle_pin_tab(self, idx: int) -> None:
        if 0 <= idx < len(self._tabs_data):
            st = self._tabs_data[idx].state
            st.pinned = not st.pinned
            self.tab_bar.set_tab_pinned(idx, st.pinned)
            title = st.path.name or "/"
            self.tab_bar.setTabText(idx, f"{glyph('pin')} {title}" if st.pinned else title)
            self._sync_tab_views()

    def _on_tab_moved(self, from_idx: int, to_idx: int) -> None:
        item = self._tabs_data.pop(from_idx)
        self._tabs_data.insert(to_idx, item)
        self._sync_tab_views()

    def _on_tab_changed(self, idx: int) -> None:
        self.inspector.stop_media()
        if 0 <= idx < len(self._tabs_data):
            self._sync_tab_views()
            self._load_pane("primary", self._tabs_data[idx])
        self._sync_terminal_directory()

    def _sync_terminal_directory(self) -> None:
        panel = getattr(self, "terminal_panel", None)
        if panel is None or panel.isHidden():
            return
        if not bool(self._core.config.get("terminal.follow_directory", True)):
            return
        try:
            panel.open_in(self.current_dir())
        except Exception:
            pass

    def navigate_to(self, path: Path) -> None:
        self._navigate_to_impl(path)
        self._sync_fs_watcher()

    def _navigate_to_impl(self, path: Path) -> None:
        pane_id = self._active_pane_id if self._split_enabled else "primary"
        self._navigate_in_pane(pane_id, path)

    def _navigate_in_pane(self, pane_id: str, path: Path) -> None:
        target = path.expanduser()
        if not target.exists():
            self.toast.show_message(f"Path does not exist: {target}", "error")
            return
        if target.is_file():
            self._open_path(target)
            return
        sess = self._session_for_pane(pane_id)
        if sess is None:
            self.open_in_new_tab(target)
            return
        sess.special = ""
        sess.state.path = target
        sess.history.push(target)
        if pane_id == "primary":
            self._sync_primary_tab_label(sess)
        self._core.zoxide.record_visit(target)
        home_mod.record_visit(self._core.config, target)
        self._load_pane(pane_id, sess)

    def open_special_view(self, special: str) -> None:
        pane_id = self._active_pane_id if self._split_enabled else "primary"
        sess = self._session_for_pane(pane_id)
        if sess is None:
            return
        sess.special = special
        self._load_pane(pane_id, sess)

    def _load_tab(self, tab: _TabSession) -> None:
        self._load_pane("primary", tab)

    def _load_pane(self, pane_id: str, sess: _TabSession) -> None:
        pane = self._pane_by_id(pane_id)
        fa = pane.file_area
        folder_state = self._folder_state(sess.state.path) if bool(
            self._core.config.get("files.remember_view_per_folder", True)) else {}
        if folder_state.get("view"):
            sess.state.view_mode = str(folder_state["view"])
        fa.set_view_mode(sess.state.view_mode)

        is_active = (not self._split_enabled and pane_id == "primary") or (pane_id == self._active_pane_id)
        if is_active:
            self.toolbar.set_view_mode(sess.state.view_mode)
            self.toolbar.set_nav_state(
                sess.history.can_back(),
                sess.history.can_forward(),
                sess.state.path.parent != sess.state.path,
            )

        if sess.special == "trash":
            pane.set_path(sess.state.path, "Trash")
            if is_active:
                self.toolbar.set_path(sess.state.path, "Trash")
            items = self._core.trash.list_items()
            entries = [e for e in (self._core.browser.stat_entry(it.trash_file) for it in items) if e is not None]
            fa.set_special_entries("trash", entries, trash_items=items)
            if is_active:
                self._status_left.setText(f"Trash · {len(items)} items")
                self._status_right.setText("")
            return

        if sess.special == "home":
            pane.set_path(sess.state.path, "Start Page")
            if is_active:
                self.toolbar.set_path(sess.state.path, "Start Page")
            pinned = [b.path for k in ("favorite", "bookmark") for b in self._core.bookmarks.list_by_kind(k)]
            entries = home_mod.home_entries(self._core.config, pinned, self._core.browser.stat_entry)
            fa.set_special_entries("home", entries)
            if is_active:
                self._status_left.setText(f"Start Page · {len(entries)} folders")
                self._status_right.setText("")
            return

        if sess.special == "recent":
            pane.set_path(sess.state.path, "Recent Files")
            if is_active:
                self.toolbar.set_path(sess.state.path, "Recent Files")
            entries = self._core.browser.list_recent_files(self._core.paths.recent_files_xbel)
            fa.set_special_entries("recent", entries)
            if is_active:
                self._status_left.setText(f"Recent Files · {len(entries)} items")
                self._status_right.setText("")
            return

        if sess.special == "starred" or sess.special.startswith("tag:"):
            tag = tags_mod.STAR_TAG if sess.special == "starred" else sess.special[4:]
            title = "Starred" if sess.special == "starred" else f"Tag: {tag}"
            pane.set_path(sess.state.path, title)
            if is_active:
                self.toolbar.set_path(sess.state.path, title)
            found = []
            for tagged in tags_mod.tagged_paths(self._core.config, tag):
                entry = self._core.browser.stat_entry(tagged)
                if entry is not None:
                    found.append(entry)
            found.sort(key=lambda e: e.name.lower())
            fa.set_special_entries("tag", found)
            if is_active:
                self._status_left.setText(f"{title} · {len(found)} items")
                self._status_right.setText("")
            return

        path = sess.state.path
        pane.set_path(path)
        if is_active:
            self.toolbar.set_path(path)
            try:
                self.sidebar.mark_current(path)
            except Exception:
                pass
            self.search_panel.set_context_dirs(path)
        show_hidden = bool(self._core.config.get("files.show_hidden", False))
        sort_by = str(folder_state.get("sort_by") or self._core.config.get("files.sort_by", "name"))
        asc = bool(folder_state.get("sort_ascending", self._core.config.get("files.sort_ascending", True)))
        folders_first = bool(self._core.config.get("files.folders_first", True))
        follow = bool(self._core.config.get("files.follow_symlinks", False))

        # Listing runs off the UI thread, so a big folder on a slow disk shows a
        # loading state instead of freezing the whole window.
        if fa.directory != path or fa.model.rowCount() == 0:
            fa.show_loading(path)
        self._scanner.submit(
            pane_id,
            path,
            show_hidden=show_hidden,
            sort_by=sort_by,
            ascending=asc,
            folders_first=folders_first,
            follow_symlinks=follow,
        )
        if is_active:
            try:
                _, _, free_b = self._core.browser.disk_usage(path)
                self._free_space_text = f"Free space: {format_size(free_b)}"
            except OSError:
                self._free_space_text = ""
            self._refresh_git(path)

    def _on_directory_ready(self, pane_id: str, path_str: str, entries: list) -> None:
        pane = self._pane_by_id(pane_id)
        fa = pane.file_area
        if str(fa.directory) != path_str:
            return  # the user moved on before this scan finished
        fa.set_directory_entries(Path(path_str), entries)
        is_active = (not self._split_enabled and pane_id == "primary") or pane_id == self._active_pane_id
        if is_active:
            self._status_left.setText(f"{len(entries)} items")
            self.inspector.inspect_entry(None)

    def _on_directory_failed(self, pane_id: str, path_str: str, message: str) -> None:
        self.toast.show_message(f"Cannot read {path_str}: {message}", "error")
        pane = self._pane_by_id(pane_id)
        if str(pane.file_area.directory) == path_str:
            pane.file_area.set_directory_entries(Path(path_str), [])

    def refresh(self) -> None:
        tab = self.current_tab()
        if tab:
            self._load_pane("primary", tab)
        if self._split_enabled:
            self._load_pane("secondary", self._secondary_session)
        self._sync_fs_watcher()

    # ---- live folder updates ---------------------------------------
    def _watched_dirs(self) -> set[str]:
        dirs: set[str] = set()
        try:
            cur = self.current_dir()
        except Exception:
            cur = None
        if cur is not None and Path(cur).is_dir():
            dirs.add(str(cur))
        if self._split_enabled:
            try:
                other = self._secondary_session.state.path
            except Exception:
                other = None
            if other is not None and Path(other).is_dir():
                dirs.add(str(other))
        return dirs

    def _sync_fs_watcher(self) -> None:
        """Point the watcher at the folders that are on screen right now."""
        wanted = self._watched_dirs() if bool(self._core.config.get("files.live_refresh", True)) else set()
        stale = self._fs_watched - wanted
        fresh = wanted - self._fs_watched
        if stale:
            self._fs_watcher.removePaths(sorted(stale))
        if fresh:
            self._fs_watcher.addPaths(sorted(fresh))
        self._fs_watched = wanted

    def _on_watched_dir_changed(self, path: str) -> None:
        # Coalesce bursts (a paste fires one event per file).
        self._fs_refresh_timer.start()

    def _refresh_after_fs_change(self) -> None:
        if self._leave_vanished_folders():
            return
        self.refresh()

    def _leave_vanished_folders(self) -> bool:
        """If a shown folder no longer exists, move that pane to the nearest folder that does."""
        if not is_qt_valid(self) or not bool(self._core.config.get("files.live_refresh", True)):
            return False
        moved = False
        for pane_id in ("primary", "secondary") if self._split_enabled else ("primary",):
            sess = self._session_for_pane(pane_id)
            if sess is None or sess.special:
                continue
            path = Path(sess.state.path)
            if path.is_dir():
                continue
            target = path.parent
            while target != target.parent and not target.is_dir():
                target = target.parent
            self.toast.show_message(f"{path.name or str(path)} no longer exists. Showing {target}", "warning")
            self._navigate_in_pane(pane_id, target)
            moved = True
        return moved

    def go_back(self) -> None:
        pane_id = self._active_pane_id if self._split_enabled else "primary"
        sess = self._session_for_pane(pane_id)
        if sess and sess.history.can_back():
            p = sess.history.back()
            if p:
                sess.special = ""
                sess.state.path = p
                if pane_id == "primary":
                    self._sync_primary_tab_label(sess)
                self._load_pane(pane_id, sess)

    def go_forward(self) -> None:
        pane_id = self._active_pane_id if self._split_enabled else "primary"
        sess = self._session_for_pane(pane_id)
        if sess and sess.history.can_forward():
            p = sess.history.forward()
            if p:
                sess.special = ""
                sess.state.path = p
                if pane_id == "primary":
                    self._sync_primary_tab_label(sess)
                self._load_pane(pane_id, sess)

    def go_up(self) -> None:
        cur = self.current_dir()
        if cur.parent != cur:
            self.navigate_to(cur.parent)

    def apply_sidebar_side(self) -> None:
        """Put the navigation sidebar on the left or the right of the file area."""
        right = str(self._core.config.get("sidebars.left_side", "left")) == "right"
        order = [self.inspector, self._center_box, self._left_panel] if right else [
            self._left_panel, self._center_box, self.inspector
        ]
        for widget in order:
            self.splitter.addWidget(widget)
        self._left_panel.setVisible(bool(self._core.config.get("sidebars.left_visible", True)))
        self.inspector.setVisible(bool(self._core.config.get("sidebars.right_visible", True)))
        lw = int(self._core.config.get("sidebars.left_width", 220))
        rw = int(self._core.config.get("sidebars.right_width", 290))
        middle = max(450, 1260 - lw - rw)
        self.splitter.setSizes([rw, middle, lw] if right else [lw, middle, rw])

    def set_group_by(self, key: str) -> None:
        """Group the detailed list by type, date, size or first letter."""
        pane_id = self._active_pane_id if self._split_enabled else "primary"
        pane = self._pane_by_id(pane_id)
        pane.file_area.set_group_by(key)
        if pane.file_area._view_mode != "detailed":
            self.set_view_mode("detailed")

    def set_view_mode(self, mode: str) -> None:
        pane_id = self._active_pane_id if self._split_enabled else "primary"
        sess = self._session_for_pane(pane_id)
        if sess:
            sess.state.view_mode = mode
        self.toolbar.set_view_mode(mode)
        self._pane_by_id(pane_id).file_area.set_view_mode(mode)
        self._remember_folder_state()

    def _folder_state(self, path: Optional[Path]) -> dict:
        """Per-folder view mode and sort order, so a folder reopens how it was left."""
        if path is None:
            return {}
        per_folder = self._core.config.get("files.per_folder", {}) or {}
        if not isinstance(per_folder, dict):
            return {}
        state = per_folder.get(str(path))
        return state if isinstance(state, dict) else {}

    def _remember_folder_state(self, path: Optional[Path] = None) -> None:
        if not bool(self._core.config.get("files.remember_view_per_folder", True)):
            return
        target = path or self.current_dir()
        if target is None or not target.is_dir():
            return
        sess = self.current_tab()
        per_folder = dict(self._core.config.get("files.per_folder", {}) or {})
        per_folder[str(target)] = {
            "view": sess.state.view_mode if sess else str(self._core.config.get("files.default_view", "grid")),
            "sort_by": str(self._core.config.get("files.sort_by", "name")),
            "sort_ascending": bool(self._core.config.get("files.sort_ascending", True)),
        }
        if len(per_folder) > 200:
            for key in list(per_folder.keys())[: len(per_folder) - 200]:
                per_folder.pop(key, None)
        self._core.config.set("files.per_folder", per_folder, save=False)

    def toggle_star_entries(self, entries: list) -> None:
        if not entries:
            return
        starred = [tags_mod.toggle_star(e.path, self._core.config) for e in entries]
        self.file_area().refresh_tags()
        self.refresh_sidebar()
        self.toast.show_message("Starred" if any(starred) else "Unstarred", "success")

    def add_tag_to_entries(self, entries: list) -> None:
        if not entries:
            return
        from PySide6.QtWidgets import QInputDialog

        existing = ", ".join(sorted(tags_mod.all_tags(self._core.config)))
        hint = f"Existing tags: {existing}" if existing else "One tag, letters and dashes"
        tag, ok = QInputDialog.getText(self, "Add tag", f"Tag for {len(entries)} item(s).\n{hint}", text="")
        if not ok or not str(tag).strip():
            return
        value = tags_mod.clean_tag(str(tag))
        for entry in entries:
            tags_mod.add_tag(entry.path, self._core.config, value)
        self.file_area().refresh_tags()
        self.refresh_sidebar()
        self.toast.show_message(f"Tagged {len(entries)} item(s) '{value}'", "success")

    def add_tag_to_entries_named(self, entries: list, tag: str) -> None:
        for entry in entries:
            tags_mod.add_tag(entry.path, self._core.config, tag)
        self.file_area().refresh_tags()
        self.refresh_sidebar()

    def remove_tag_from_entries(self, entries: list, tag: str) -> None:
        for entry in entries:
            tags_mod.remove_tag(entry.path, self._core.config, tag)
        self.file_area().refresh_tags()
        self.refresh_sidebar()

    def clear_tags(self, entries: list) -> None:
        tags_mod.bulk_set_tags([e.path for e in entries], self._core.config, [])
        self.file_area().refresh_tags()
        self.refresh_sidebar()

    def refresh_sidebar(self) -> None:
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None and hasattr(sidebar, "rebuild"):
            sidebar.rebuild()

    def toggle_hidden(self) -> None:
        cur = bool(self._core.config.get("files.show_hidden", False))
        self.set_show_hidden(not cur)

    def set_show_hidden(self, show: bool) -> None:
        self._core.config.set("files.show_hidden", show)
        self.toolbar.btn_hidden.setChecked(show)
        self.refresh()

    def _on_sort_requested(self, key: str, ascending: bool) -> None:
        self._core.config.set("files.sort_by", key, save=False)
        self._core.config.set("files.sort_ascending", ascending, save=True)
        self._remember_folder_state()
        self.refresh()

    def set_sort(self, key: str) -> None:
        self._core.config.set("files.sort_by", key)
        self._remember_folder_state()
        self.refresh()

    def toggle_sort_order(self) -> None:
        cur = bool(self._core.config.get("files.sort_ascending", True))
        self._core.config.set("files.sort_ascending", not cur)
        self._remember_folder_state()
        self.refresh()

    def _toggle_inspector(self) -> None:
        vis = not self.inspector.isVisible()
        self.inspector.setVisible(vis)
        self._core.config.set("sidebars.right_visible", vis)
        try:
            self.toolbar.btn_inspector.setChecked(vis)
        except Exception:  # noqa: BLE001 - toolbar may not be built yet
            pass
        if vis:
            self.inspector.show_git_changes_for(self.file_area().selected_entries())

    def _on_pane_selection_changed(self, pane_id: str, entries: list[FileEntry]) -> None:
        if self._split_enabled and pane_id != self._active_pane_id:
            return
        pane_fa = self._pane_by_id(pane_id).file_area
        if not entries:
            self._status_left.setText(f"{pane_fa.model.rowCount()} items")
            self.inspector.inspect_entry(None)
            self.search_panel.set_context_dirs(self.current_dir(), None)
            return
        total_sel = sum(e.size for e in entries if not e.is_dir)
        self.inspector.inspect_selection(entries)
        if len(entries) == 1:
            e = entries[0]
            self._status_left.setText(f"Selected: {e.name}" + ("" if e.is_dir else f" ({format_size(e.size)})"))
            self.search_panel.set_context_dirs(self.current_dir(), e.path if e.is_dir else None)
        else:
            self._status_left.setText(f"{len(entries)} items selected ({format_size(total_sel)})")

    def _open_pane_context_menu(self, pane_id: str, global_pos: QPoint, entries: list[FileEntry]) -> None:
        if self._split_enabled:
            self._set_active_pane(pane_id)
        fa = self._pane_by_id(pane_id).file_area
        self._context_builder.show_menu(
            fa,
            global_pos,
            entries,
            fa.active_context_dir(),
            special_mode=fa.special_mode(),
            split_active=self._split_enabled,
        )

    def _open_entry_in_pane(self, pane_id: str, entry: FileEntry) -> None:
        if self._split_enabled:
            self._set_active_pane(pane_id)
        if entry.is_dir:
            self._navigate_in_pane(pane_id, entry.path)
        else:
            self._open_path(entry.path)

    def _on_files_dropped_on_pane_header(self, pane_id: str, sources: list[Path], target: Path, op: str) -> None:
        if self._split_enabled:
            self._set_active_pane(pane_id)
        self.handle_files_drop(sources, target, op)

    # --- File Actions ---
    def _restore_music_bar(self) -> None:
        """Bring back last session's queue, paused, when the bar is enabled."""
        if not bool(self._core.config.get("player.music_bar", True)):
            return
        if not bool(self._core.config.get("player.restore_on_start", True)):
            return
        bar = self._ensure_music_bar()
        if bar.restore_last(autoplay=False):
            bar.show()

    def _should_play_in_bar(self, path: Path) -> bool:
        """Audio goes to the music bar, unless the bar is switched off."""
        if not bool(self._core.config.get("player.music_bar", True)):
            return False
        if not bool(self._core.config.get("player.open_audio_in_bar", True)):
            return False
        try:
            mime = self._core.mime.detect_mime(path)
        except Exception:
            return False
        return mime.startswith("audio/")

    def add_to_music_queue(self, paths: list[Path]) -> None:
        bar = self._ensure_music_bar()
        count = bar.enqueue_paths(paths)
        bar.show()
        if count:
            self.toast.show_message(f"Added {count} track{'s' if count != 1 else ''} to the queue")

    def play_in_music_bar(self, paths: list[Path], start: int = 0) -> None:
        """Queue audio in the persistent bar, with the rest of the folder behind it."""
        if not paths:
            return
        first = Path(paths[0])
        try:
            siblings = [e.path for e in self._core.browser.list_directory(first.parent) if not e.is_dir]
        except Exception:
            siblings = []
        audio = [p for p in siblings if self._should_play_in_bar(p)] or [Path(p) for p in paths]
        index = audio.index(first) if first in audio else max(0, int(start))
        bar = self._ensure_music_bar()
        bar.play_paths(audio, index)
        bar.show()

    def open_entry(self, entry: FileEntry) -> None:
        if entry.is_dir:
            self.navigate_to(entry.path)
        else:
            self._open_path(entry.path)

    def _reveal_search_result(self, path: Path) -> None:
        """A search hit means: open its folder with the file selected."""
        target = path if path.is_dir() else path.parent
        self.navigate_to(target)
        if not path.is_dir():
            QTimer.singleShot(250, lambda: self._select_path(path))

    def _open_path(self, path: Path) -> None:
        """Open a path the way a file manager should: ask about programs and scripts."""
        from nookfm.filesystem import opening

        if path.is_dir():
            self.navigate_to(path)
            return

        from nookfm.previews.cards import is_link_file, read_link

        if is_link_file(path):
            info = read_link(path)
            if info is not None:
                self.open_link_file(info.url)
                return

        if self._should_play_in_bar(path):
            self.play_in_music_bar([path])
            return

        from nookfm.previews import playback_hub

        playback_hub.stop_all()
        self.inspector.stop_media()  # opening a file elsewhere must not leave the preview playing too

        plan = opening.classify(path)
        policy = str(self._core.config.get("opening.executables", "ask") or "ask")
        action = opening.resolve_action(plan, policy)

        if action == "error":
            self.toast.show_message(f"{path.name} is no longer there", "warning")
            return
        if action == "open":
            remembered = self._remembered_app_for(self._core.mime.detect_mime(path))
            if remembered is not None:
                self._core.mime.launch_app(remembered, [path])
                return
            if not self._core.mime.open_file(path):
                self.choose_open_with_paths([path])
            return

        if action == "ask":
            action = self._ask_how_to_open(path, plan)
            if action in ("cancel", ""):
                return

        if action in ("run", "run_in_terminal"):
            if plan.needs_exec_bit:
                if not self._offer_exec_bit(path):
                    return
                plan.needs_exec_bit = False
                plan = opening.classify(path)
            if plan.kind == "desktop_entry":
                if not opening.launch_desktop_entry(path):
                    self.toast.show_message(f"Could not launch {path.name}", "error")
                return
            in_term = action == "run_in_terminal" or (action == "run" and plan.wants_terminal and not plan.kind == "executable")
            pref = str(self._core.config.get("general.preferred_terminal", "auto"))
            if not opening.run_program(path, in_terminal=in_term, preferred_terminal=pref):
                self.toast.show_message(f"Could not run {path.name}", "error")
            return

        # action == "display": hand it to whatever edits this type
        if not self._core.mime.open_file(path):
            self.choose_open_with_paths([path])

    def _ask_how_to_open(self, path: Path, plan) -> str:
        """Run / Run in Terminal / Display / Cancel, defaulting to the sensible one."""
        from PySide6.QtWidgets import QMessageBox

        from nookfm.filesystem import opening

        box = QMessageBox(self)
        box.setWindowTitle("Open Program")
        box.setIcon(QMessageBox.Icon.Question)
        if plan.needs_exec_bit:
            box.setText(f"{path.name} is not marked as executable.")
            box.setInformativeText(
                "Run it anyway? NookFM can mark it executable first. "
                + (plan.reason or "")
            )
        else:
            box.setText(f"{path.name} is a program.")
            box.setInformativeText((plan.reason or "Running it executes code.") + " What should NookFM do?")
        run_btn = box.addButton("Run", QMessageBox.ButtonRole.AcceptRole)
        term_btn = box.addButton("Run in Terminal", QMessageBox.ButtonRole.AcceptRole)
        display_btn = box.addButton("Display", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        if plan.needs_exec_bit:
            term_btn.setEnabled(False)
        default = opening.default_terminal_action(plan) if not plan.needs_exec_bit else "run"
        box.setDefaultButton(term_btn if default == "run_in_terminal" else run_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is run_btn:
            return "run"
        if clicked is term_btn:
            return "run_in_terminal"
        if clicked is display_btn:
            return "display"
        return "cancel"

    def _offer_exec_bit(self, path: Path) -> bool:
        """Mark a file executable, when the setting allows asking."""
        from PySide6.QtWidgets import QMessageBox

        if not bool(self._core.config.get("opening.offer_exec_bit", True)):
            self.toast.show_message(f"{path.name} is not executable", "warning")
            return False
        answer = QMessageBox.question(
            self,
            "Make Executable",
            f"{path.name} is not marked as executable.\n\nMark it executable so it can run?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        from nookfm.filesystem import opening

        if not opening.make_executable(path):
            self.toast.show_message(f"Could not change permissions on {path.name}", "error")
            return False
        self.refresh()
        self.toast.show_message(f"Marked {path.name} executable", "info")
        return True

    def choose_open_with_paths(self, paths: list[Path]) -> None:
        """Open With for bare paths (used when nothing is registered for a type)."""
        entries = [e for p in paths if (e := self._core.browser.stat_entry(p)) is not None]
        if entries:
            self.choose_open_with(entries)
        else:
            self.toast.show_message("No application found for this file", "warning")

    def choose_open_with(self, entries: list[FileEntry]) -> None:
        from nookfm.ui.dialogs.open_with import OpenWithDialog

        if not entries:
            return
        apps = self._core.mime.list_all_applications()
        saved_commands = [str(c) for c in (self._core.config.get("files.open_with_commands", []) or [])]
        mime = str(getattr(entries[0], "mime_type", "") or "")
        targets = [e.path for e in entries]
        remembered = self._remembered_app_for(mime)
        default_app = remembered or self._system_default_for(mime)
        recommended = self._core.mime.apps_for_mime(mime) if mime else []
        ordered = recommended + [a for a in apps if a not in recommended]
        dialog = OpenWithDialog(
            self,
            ordered,
            mime=mime,
            default_id=getattr(default_app, "desktop_id", "") if default_app else "",
            targets=targets,
            remember=bool(self._core.config.get("files.remember_open_with", False)),
            custom_commands=saved_commands,
        )
        if dialog.exec() != OpenWithDialog.DialogCode.Accepted or dialog.chosen is None:
            return
        chosen = dialog.chosen
        from nookfm.filesystem.mime import is_custom_app

        if is_custom_app(chosen) and chosen.exec_cmd not in saved_commands:
            self._core.config.set("files.open_with_commands", (saved_commands + [chosen.exec_cmd])[-12:])
        self._core.mime.launch_app(chosen, targets)
        if dialog.remember_for_type or dialog.set_as_default:
            self._store_open_with(mime, chosen.desktop_id)
        if dialog.set_as_default and not is_custom_app(chosen):
            self._register_default(mime, chosen.desktop_id)

    @staticmethod
    def _takes_files(app) -> bool:
        """True for programs that can open a file: they declare a type or a %f/%u placeholder."""
        if getattr(app, "mime_types", ()):
            return True
        cmd = str(getattr(app, "exec_cmd", "") or "")
        return any(token in cmd for token in ("%f", "%F", "%u", "%U"))

    def _remembered_app_for(self, mime: str):
        if not mime:
            return None
        mapping = self._core.config.get("files.open_with", {}) or {}
        desktop_id = mapping.get(mime) if isinstance(mapping, dict) else None
        if not desktop_id:
            return None
        if str(desktop_id).startswith("custom:"):
            from nookfm.filesystem.mime import custom_app

            return custom_app(str(desktop_id)[len("custom:"):])
        for app in self._core.mime.list_all_applications():
            if app.desktop_id == desktop_id:
                return app
        return None

    def _store_open_with(self, mime: str, desktop_id: str) -> None:
        if not mime:
            return
        mapping = dict(self._core.config.get("files.open_with", {}) or {})
        mapping[mime] = desktop_id
        self._core.config.set("files.open_with", mapping)

    def _system_default_for(self, mime: str):
        """The desktop's current default program for a type, when gio can say."""
        if not mime:
            return None
        import shutil as _shutil
        import subprocess as _sp

        gio = _shutil.which("gio")
        if not gio:
            return None
        try:
            out = _sp.run([gio, "mime", mime], capture_output=True, text=True, timeout=5).stdout
        except (OSError, _sp.SubprocessError):
            return None
        desktop_id = ""
        for line in out.splitlines():
            if line.strip().lower().startswith("default application"):
                desktop_id = line.split(":", 1)[1].strip()
                break
        if not desktop_id:
            return None
        for app in self._core.mime.list_all_applications():
            if app.desktop_id == desktop_id:
                return app
        return None

    def _register_default(self, mime: str, desktop_id: str) -> None:
        if not mime or not desktop_id:
            return
        import shutil as _shutil
        import subprocess as _sp

        gio = _shutil.which("gio")
        if not gio:
            self.toast.show_message("gio is not available, so the system default was not changed", "warning")
            return
        try:
            _sp.run([gio, "mime", mime, desktop_id], capture_output=True, text=True, timeout=5)
            self.toast.show_message(f"Default for {mime} set to {desktop_id}", "success")
        except (OSError, _sp.SubprocessError):
            self.toast.show_message("Could not register the default application", "warning")

    def open_terminal(self, directory: Path) -> None:
        pref = str(self._core.config.get("general.preferred_terminal", "auto"))
        if not self._core.mime.open_terminal(directory, preferred=pref):
            self.toast.show_message("No supported terminal emulator found (xfce4-terminal, kitty, alacritty, foot, xterm).", "warning")

    def run_custom_shortcut_command(self, item) -> None:
        """Run a user-configured custom command shortcut from the left sidebar."""
        cmd = getattr(item, "command", "").strip()
        if not cmd:
            return
        wd_raw = getattr(item, "working_dir", "").strip()
        cwd = Path(wd_raw).expanduser() if wd_raw else self.current_dir()
        if not cwd.is_dir():
            cwd = self.current_dir()
        selected = [e.path for e in self.file_area().selected_entries()]
        pref_term = str(self._core.config.get("general.preferred_terminal", "auto"))
        ok = self._core.mime.run_custom_command(
            cmd,
            working_dir=cwd,
            selected_paths=selected,
            run_in_terminal=bool(getattr(item, "run_in_terminal", False)),
            preferred_terminal=pref_term,
        )
        if ok:
            self.toast.show_message(f"Ran shortcut command: {item.name}", "info")
        else:
            self.toast.show_message(f"Failed to launch command: {cmd}", "error")

    def open_new_window(self, path: Path) -> None:
        win = MainWindow(self._core, start_path=path)
        win.show()

    def create_new_folder(self, target_dir: Optional[Path] = None) -> None:
        dest = target_dir if isinstance(target_dir, Path) else self.current_dir()
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:", text="New Folder")
        if ok and name.strip():
            try:
                created = self._core.operations.create_folder(dest, name.strip())
                self._core.undo.push(CreateAction(created))
                self.refresh()
            except Exception as exc:
                self.toast.show_message(str(exc), "error")

    def create_new_file(self, target_dir: Optional[Path] = None) -> None:
        dest = target_dir if isinstance(target_dir, Path) else self.current_dir()
        name, ok = QInputDialog.getText(self, "New File", "File name:", text="untitled.txt")
        if ok and name.strip():
            try:
                created = self._core.operations.create_file(dest, name.strip())
                self._core.undo.push(CreateAction(created))
                self.refresh()
            except Exception as exc:
                self.toast.show_message(str(exc), "error")

    def create_new_launcher(self, target_dir: Optional[Path] = None) -> None:
        dest = target_dir if isinstance(target_dir, Path) else self.current_dir()
        from nookfm.ui.dialogs.misc import NewLauncherDialog

        dlg = NewLauncherDialog(self)
        if dlg.exec() and dlg.name_edit.text().strip() and dlg.exec_edit.text().strip():
            try:
                self._core.operations.create_desktop_launcher(
                    dest,
                    dlg.name_edit.text().strip(),
                    dlg.exec_edit.text().strip(),
                    dlg.comment_edit.text().strip(),
                    terminal=dlg.terminal_cb.isChecked(),
                )
                self.refresh()
            except Exception as exc:
                self.toast.show_message(str(exc), "error")

    def change_icon(self, entries: list[FileEntry]) -> None:
        """Pick an image or SVG and use it as this file's or folder's icon."""
        from PySide6.QtWidgets import QFileDialog

        from nookfm.filesystem import custom_icons

        if not entries:
            return
        start = str(self.current_dir())
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Choose an icon",
            start,
            "Icons (*.svg *.png *.jpg *.jpeg *.webp *.ico *.xpm);;All files (*)",
        )
        if not chosen:
            return
        icon = Path(chosen)
        done = 0
        for entry in entries:
            if custom_icons.set_custom_icon(entry.path, icon, self._core.config):
                done += 1
        if done:
            self.toast.show_message(f"Icon set for {done} item(s)", "info")
            self.refresh()
        else:
            self.toast.show_message("Could not set that icon", "warning")

    def reset_icon(self, entries: list[FileEntry]) -> None:
        """Back to the normal icon for these paths."""
        from nookfm.filesystem import custom_icons

        for entry in entries:
            custom_icons.clear_custom_icon(entry.path, self._core.config)
        self.toast.show_message("Icon reset", "info")
        self.refresh()

    def create_symlink_for(self, entry: FileEntry) -> None:
        name, ok = QInputDialog.getText(self, "Create Symbolic Link", "Symlink name:", text=f"{entry.name} (symlink)")
        if ok and name.strip():
            try:
                self._core.operations.create_symlink(entry.path, self.current_dir() / name.strip())
                self.refresh()
            except Exception as exc:
                self.toast.show_message(str(exc), "error")

    def rename_selection(self) -> None:
        """F2: inline rename for one item, Thunar-style bulk rename for several."""
        entries = self.file_area().selected_entries()
        if not entries:
            return
        if len(entries) == 1:
            self.rename_entry(entries[0])
        else:
            self.batch_rename(entries)

    def rename_entry(self, entry: FileEntry) -> None:
        """Rename in place when the active view can edit, otherwise ask in a dialog."""
        if self._begin_inline_rename(entry):
            return
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=entry.name)
        if ok and name.strip() and name.strip() != entry.name:
            try:
                old_path = entry.path
                new_path = self._core.operations.rename(entry.path, name.strip())
                tags_mod.follow_move(old_path, new_path, self._core.config)
                self._core.undo.push(RenameAction(entry.path, new_path))
                self.refresh()
            except Exception as exc:
                self.toast.show_message(str(exc), "error")

    def _begin_inline_rename(self, entry: FileEntry) -> bool:
        fa = self.file_area()
        view = fa._active_item_view()
        if view is None or not fa.supports_inline_rename():
            return False
        index = fa.index_for_path(entry.path)
        if index is None:
            return False
        view.setFocus()
        view.setCurrentIndex(index)
        view.scrollTo(index)
        view.edit(index)
        QTimer.singleShot(0, lambda: self._select_rename_stem(entry.name))
        return True

    def _select_rename_stem(self, name: str) -> None:
        """Select the basename and leave the extension, the way Thunar does."""
        widget = QApplication.focusWidget()
        if widget is None or not hasattr(widget, "setSelection"):
            return
        stem = name if name.startswith(".") else Path(name).stem
        try:
            widget.setSelection(0, len(stem))
        except Exception:
            pass

    def _on_inline_rename_done(self, old_path: str, new_path: str) -> None:
        self._core.undo.push(RenameAction(Path(old_path), Path(new_path)))
        self.refresh()
        self._select_path(Path(new_path))

    def _select_path(self, path: Path) -> None:
        fa = self.file_area()
        view = fa._active_item_view()
        index = fa.index_for_path(path)
        if view is None or index is None:
            return
        view.setCurrentIndex(index)
        view.scrollTo(index)
        model = view.selectionModel()
        if model is not None:
            model.select(index, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def undo_last(self) -> None:
        """Ctrl+Z: put back the last rename, move, copy, trash or create."""
        if not self._core.undo.can_undo():
            self.toast.show_message("Nothing to undo yet", "info")
            return
        worked, label = self._core.undo.undo()
        if not worked:
            self.toast.show_message(f"Could not undo: {label}", "warning")
            return
        self.refresh()
        self.toast.show_message(f"Undone: {label}", "success")

    def batch_rename(self, entries: list[FileEntry]) -> None:
        """Thunar-style bulk rename for a selection."""
        if not entries:
            return
        from nookfm.ui.dialogs.bulk_rename import BulkRenameDialog

        dlg = BulkRenameDialog(self._core, list(entries), self)
        dlg.exec()
        renamed = getattr(dlg, "renamed", 0)
        errors = getattr(dlg, "errors", [])
        if renamed:
            self.toast.show_message(
                f"Renamed {renamed} item(s)" + (f"; {len(errors)} failed" if errors else ""),
                "warning" if errors else "success",
            )
        elif errors:
            self.toast.show_message(f"Rename failed: {errors[0]}", "error")
        self.refresh()

    def open_batch_actions(self, initial_paths: Optional[list[Path]] = None, initial_tab: int = 0) -> None:
        paths = initial_paths if initial_paths is not None else [e.path for e in self.file_area().selected_entries()]
        from nookfm.ui.dialogs.batch_actions import BatchActionsDialog

        dlg = BatchActionsDialog(
            self._core,
            initial_paths=paths,
            current_dir=self.current_dir(),
            initial_tab=initial_tab,
            parent=self,
        )
        dlg.batch_completed.connect(self._schedule_refresh)
        dlg.exec()

    def run_custom_action(self, action, entries: list[FileEntry]) -> None:
        from nookfm.core.custom_actions import run_action

        if getattr(action, "confirm", False):
            from PySide6.QtWidgets import QMessageBox

            names = ", ".join(e.name for e in entries[:3])
            more = f" and {len(entries) - 3} more" if len(entries) > 3 else ""
            answer = QMessageBox.question(self, action.name, f"Run '{action.command}' on {names}{more}?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            pref = str(self._core.config.get("general.preferred_terminal", "auto"))
            run_action(action, [e.path for e in entries], self.current_dir(), preferred_terminal=pref)
            self.toast.show_message(f"Ran {action.name}", "info")
        except Exception as exc:  # missing binary, bad quoting, permissions
            self.toast.show_message(f"Custom action failed: {exc}", "error")

    def edit_custom_actions(self) -> None:
        from nookfm.ui.dialogs.custom_actions_editor import CustomActionsEditor

        dialog = CustomActionsEditor(self._core, self)
        if dialog.exec() == CustomActionsEditor.DialogCode.Accepted:
            self.toast.show_message(f"{len(dialog.actions())} custom action(s) saved", "success")

    def add_custom_action(self) -> None:
        self.edit_custom_actions()

    def copy_paths(self, paths: list[Path]) -> None:
        if paths:
            self._core.clipboard.copy_paths(paths, cut=False)
            self.toast.show_message(f"Copied {len(paths)} item(s) to clipboard", "info")

    def cut_paths(self, paths: list[Path]) -> None:
        if paths:
            self._core.clipboard.copy_paths(paths, cut=True)
            self.toast.show_message(f"Cut {len(paths)} item(s) to clipboard", "info")

    def copy_entries(self, entries: list[FileEntry]) -> None:
        self.copy_paths([e.path for e in entries])

    def cut_entries(self, entries: list[FileEntry]) -> None:
        self.cut_paths([e.path for e in entries])

    def paste_into_current(self) -> None:
        self.paste_into_folder(self.current_dir())

    def _refresh_git(self, path: Optional[Path]) -> None:
        """Ask git for this folder's status off the UI thread; paint when it answers."""
        if path is None:
            return
        future = self._core.git.status_async(path)
        future.add_done_callback(
            lambda fut: self._git_ready_sig.emit(None if fut.exception() else fut.result())
        )

    def _on_git_status(self, status) -> None:
        self._git_status = status
        files = {}
        show_badges = bool(self._core.config.get("git.show_badges", True))
        if show_badges and status is not None and getattr(status, "is_repo", False):
            files = {str(p): st for p, st in status.files.items()}
        for pane in self._built_panes():
            try:
                pane.file_area.model.set_git_status(files)
            except Exception:  # noqa: BLE001 - badges are decoration, never fatal
                pass
        parts = []
        show_branch = bool(self._core.config.get("git.show_branch", True))
        if show_branch and status is not None and getattr(status, "is_repo", False) and status.summary():
            parts.append(status.summary())
        if getattr(self, "_free_space_text", ""):
            parts.append(self._free_space_text)
        self._status_right.setText("   ·   ".join(parts))

    def show_git_diff(self, entry: FileEntry) -> None:
        from nookfm.ui.dialogs.diff import DiffDialog

        DiffDialog(self._core, entry.path, self).exec()

    def _conflict_policy(self) -> ConflictAction:
        policy = str(self._core.config.get("operations.default_conflict_action", "ask"))
        try:
            return ConflictAction(policy)
        except ValueError:
            return ConflictAction.RENAME

    def _conflict_prompt_for(self, sources: list[Path], dest_dir: Path) -> ConflictPrompt | None:
        """Ask only when something really clashes and the user asked to be asked."""
        if str(self._core.config.get("operations.default_conflict_action", "ask")) != "ask":
            return None
        if not any((dest_dir / src.name).exists() for src in sources):
            return None
        return ConflictPrompt(self)

    def _report_transfer(
        self,
        rec,
        verb: str,
        requested: int,
        created: list[Path],
        prompt: ConflictPrompt | None,
    ) -> None:
        """Never leave a copy or move silent: failures, skips and no-ops all say so."""
        if rec.status.value == "cancelled":
            self.toast.show_message(f"{verb.lower().rstrip('d')} cancelled", "info")
            return
        if rec.status.value != "completed":
            detail = rec.error or rec.message or "unknown error"
            self.toast.show_message(f"{verb} {requested} item(s) failed: {detail}", "error")
            return
        skipped = prompt.skipped if prompt is not None else max(0, requested - len(created))
        if not created:
            reason = f" Skipped {skipped} existing item(s)." if skipped else ""
            self.toast.show_message(f"{verb}: nothing changed.{reason}", "warning")
            return
        if skipped:
            self.toast.show_message(
                f"{verb} {len(created)} item(s); skipped {skipped} existing one(s)", "warning"
            )

    def paste_into_folder(self, dest_dir: Path) -> None:
        payload = self._core.clipboard.get_paths()
        if not payload.paths:
            self.paste_link_if_url(dest_dir)
            return
        prompt = self._conflict_prompt_for(payload.paths, dest_dir)
        conflict_act = ConflictAction.RENAME if prompt is not None else self._conflict_policy()
        op_name = "Move" if payload.is_cut else "Copy"

        moved_pairs: list[tuple[Path, Path]] = []
        replaced: Optional[list] = [] if bool(self._core.config.get("files.replace_to_trash", True)) else None
        pre_existing = {dest_dir / p.name for p in payload.paths if (dest_dir / p.name).exists()}

        def _work(ctx: TaskContext):
            if payload.is_cut:
                return self._core.operations.move_items(
                    payload.paths, dest_dir, conflict_action=conflict_act, resolver=prompt, ctx=ctx,
                    pairs_out=moved_pairs, replaced_out=replaced,
                )
            return self._core.operations.copy_items(
                payload.paths, dest_dir, conflict_action=conflict_act, resolver=prompt, ctx=ctx,
                replaced_out=replaced,
            )

        def _done(rec, res):
            created = [Path(p) for p in (res or [])]
            if payload.is_cut and rec.status.value == "completed":
                self._core.clipboard.clear_cut_state()
                for src, dst in moved_pairs:
                    tags_mod.follow_move(src, dst, self._core.config)
            if rec.status.value == "completed" and created:
                if payload.is_cut:
                    if moved_pairs:
                        self._push_transfer_undo(MoveAction(list(moved_pairs)), replaced)
                else:
                    # A folder that already existed was merged into: undo must not delete it.
                    fresh = [p for p in created if not (p in pre_existing and p.is_dir())]
                    if fresh:
                        self._push_transfer_undo(CopyAction(fresh), replaced)
            self._report_transfer(rec, "Moved" if payload.is_cut else "Copied", len(payload.paths), created, prompt)
            self._schedule_refresh()

        self._core.tasks.submit(
            operation=op_name,
            title=f"{op_name} {len(payload.paths)} item(s) -> {dest_dir.name}",
            fn=_work,
            source=str(payload.paths[0]),
            destination=str(dest_dir),
            category="file",
            pausable=True,
            indeterminate=False,
            on_done=_done,
        )

    def _push_transfer_undo(self, action, replaced) -> None:
        """Push a copy or move undo; when it replaced items (now in Trash) undo also brings them back."""
        if replaced:
            self._core.undo.push(ReplaceUndo(action, list(replaced)))
        else:
            self._core.undo.push(action)

    def duplicate_entries(self, entries: list[FileEntry]) -> None:
        if not entries:
            return
        paths = [e.path for e in entries]

        def _done(rec, res):
            if rec.status.value == "completed" and res:
                self._core.undo.push(CopyAction([Path(p) for p in res]))
            self._schedule_refresh()

        self._core.tasks.submit(
            operation="Duplicate",
            title=f"Duplicate {len(paths)} item(s)",
            fn=lambda ctx: self._core.operations.duplicate(paths, ctx=ctx),
            source=str(paths[0]),
            destination=str(paths[0].parent),
            category="file",
            pausable=True,
            indeterminate=False,
            on_done=_done,
        )

    def trash_entries(self, entries: list[FileEntry]) -> None:
        self.trash_paths([e.path for e in entries])

    def trash_paths(self, paths: list[Path]) -> None:
        if not paths:
            return
        if self._core.config.get("general.confirm_trash", False):
            ans = QMessageBox.question(self, "Move to Trash", f"Move {len(paths)} item(s) to Trash?")
            if ans != QMessageBox.StandardButton.Yes:
                return
        def _done(rec, items):
            if rec.status.value == "completed" and items:
                self._core.undo.push(TrashAction(list(items)))
                self.toast.show_message(
                    f"Moved {len(items)} item(s) to Trash · Ctrl+Z to undo", "success"
                )
            self._schedule_refresh()

        self._core.tasks.submit(
            operation="Trash",
            title=f"Trash {len(paths)} item(s)",
            fn=lambda ctx: self._core.operations.trash_items_detailed(paths, ctx=ctx),
            source=str(paths[0]),
            category="file",
            indeterminate=False,
            on_done=_done,
        )

    def _on_drop_on_tab(self, sources: list[Path], tab_idx: int, mode: str) -> None:
        if 0 <= tab_idx < len(self._tabs_data):
            sess = self._tabs_data[tab_idx]
            if not sess.special:
                self.handle_files_drop(sources, sess.state.path, mode)

    def handle_files_drop(self, sources: list[Path], target_dir: Path, mode: str = "auto") -> None:
        """Execute copy, move, or symlink for universal drag-and-drop across NookFM."""
        if not sources or not target_dir.is_dir():
            return
        op = mode
        if op == "auto":
            op = resolve_drop_operation(False, False, False, sources, target_dir)
        if not can_drop_onto_directory(sources, target_dir, operation=op):
            self.toast.show_message("Cannot drop items onto that destination", "warning")
            return

        # Dropping a file back into its own folder is a no-op, the way Thunar
        # behaves. Without this the clash dialog pops up asking about a copy of
        # a file onto itself.
        if op in ("copy", "move"):
            kept = [src for src in sources if src.parent != target_dir]
            if len(kept) != len(sources):
                if not kept:
                    return
                sources = kept

        if op == "symlink":
            created = 0
            for src in sources:
                try:
                    dst = target_dir / src.name
                    if not dst.exists():
                        self._core.operations.create_symlink(src, dst)
                        created += 1
                except Exception as exc:
                    self.toast.show_message(str(exc), "error")
            if created:
                self.toast.show_message(f"Created {created} symlink(s) in {target_dir.name}", "info")
                self._schedule_refresh()
            return

        prompt = self._conflict_prompt_for(sources, target_dir)
        conflict_act = ConflictAction.RENAME if prompt is not None else self._conflict_policy()
        is_move = op == "move"
        op_label = "Move" if is_move else "Copy"

        moved_pairs: list[tuple[Path, Path]] = []
        replaced: Optional[list] = [] if bool(self._core.config.get("files.replace_to_trash", True)) else None
        pre_existing = {target_dir / p.name for p in sources if (target_dir / p.name).exists()}

        def _work(ctx: TaskContext):
            if is_move:
                return self._core.operations.move_items(
                    sources, target_dir, conflict_action=conflict_act, resolver=prompt, ctx=ctx,
                    pairs_out=moved_pairs, replaced_out=replaced,
                )
            return self._core.operations.copy_items(
                sources, target_dir, conflict_action=conflict_act, resolver=prompt, ctx=ctx,
                replaced_out=replaced,
            )

        def _done(rec, res):
            created = [Path(p) for p in (res or [])]
            if rec.status.value == "completed" and created:
                if is_move:
                    if moved_pairs:
                        self._push_transfer_undo(MoveAction(list(moved_pairs)), replaced)
                    for src, dst in moved_pairs:
                        tags_mod.follow_move(src, dst, self._core.config)
                else:
                    fresh = [p for p in created if not (p in pre_existing and p.is_dir())]
                    if fresh:
                        self._push_transfer_undo(CopyAction(fresh), replaced)
            self._report_transfer(rec, "Moved" if is_move else "Copied", len(sources), created, prompt)
            self._schedule_refresh()

        self._core.tasks.submit(
            operation=op_label,
            title=f"{op_label} {len(sources)} item(s) -> {target_dir.name}",
            fn=_work,
            source=str(sources[0]),
            destination=str(target_dir),
            category="file",
            pausable=True,
            indeterminate=False,
            on_done=_done,
        )

    def delete_entries(self, entries: list[FileEntry]) -> None:
        if not entries:
            return
        if self._core.config.get("general.confirm_permanent_delete", True):
            ans = QMessageBox.warning(
                self,
                "Permanent Delete",
                f"Permanently delete {len(entries)} item(s)? This cannot be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        paths = [e.path for e in entries]
        self._core.tasks.submit(
            operation="Delete",
            title=f"Delete {len(paths)} item(s) permanently",
            fn=lambda ctx: self._core.operations.delete_permanently(paths, ctx=ctx),
            source=str(paths[0]),
            category="file",
            indeterminate=False,
            on_done=lambda *_: self._schedule_refresh(),
        )

    def _restore_trash_items(self, items: list[TrashedItem], _pane_id: str = "primary") -> None:
        for it in items:
            self._core.trash.restore(it)
        self.refresh()

    def _delete_trash_items(self, items: list[TrashedItem], _pane_id: str = "primary") -> None:
        ans = QMessageBox.warning(self, "Delete from Trash", f"Permanently delete {len(items)} trashed item(s)?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ans == QMessageBox.StandardButton.Yes:
            for it in items:
                self._core.trash.delete_permanently(it)
            self.refresh()

    def _empty_trash(self, _pane_id: str = "primary") -> None:
        ans = QMessageBox.warning(self, "Empty Trash", "Permanently delete all items in Trash?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ans == QMessageBox.StandardButton.Yes:
            self._core.trash.empty_trash()
            self.refresh()

    def empty_trash(self) -> None:
        self._empty_trash(self._active_pane_id)

    # --- Archives, Conversion, Search, Zoxide, Settings ---
    def compress_entries(self, entries: list[FileEntry], fmt: str) -> None:
        if not entries:
            return
        stem = entries[0].path.stem if len(entries) == 1 else "archive"
        out_path = self.current_dir() / f"{stem}.{fmt}"
        paths = [e.path for e in entries]
        self._core.tasks.submit(
            operation="Archive",
            title=f"Create {out_path.name}",
            fn=lambda ctx: create_archive(paths, out_path, fmt, ctx=ctx),
            source=str(paths[0]),
            destination=str(out_path),
            category="archive",
            pausable=True,
            indeterminate=False,
            on_done=lambda *_: self._schedule_refresh(),
        )

    def extract_archive(self, archive_path: Path, dest_dir: Path) -> None:
        self._core.tasks.submit(
            operation="Extract",
            title=f"Extract {archive_path.name} -> {dest_dir.name}/",
            fn=lambda ctx: extract_archive(archive_path, dest_dir, ctx=ctx),
            source=str(archive_path),
            destination=str(dest_dir),
            category="archive",
            pausable=True,
            indeterminate=False,
            on_done=lambda *_: self._schedule_refresh(),
        )

    def extract_archive_here(self, archive_path: Path, parent_dir: Optional[Path] = None) -> None:
        """Extract archive directly into a subfolder matching the archive's stem."""
        base = parent_dir or self.current_dir()
        dest_dir = resolve_extract_here_dir(archive_path, base)
        self.extract_archive(archive_path, dest_dir)

    def extract_archive_to_folder(self, archive_path: Path) -> None:
        d = QFileDialog.getExistingDirectory(self, "Extract Archive To", str(self.current_dir()))
        if d:
            self.extract_archive(archive_path, Path(d))

    def open_converter(self, initial_paths: list[Path]) -> None:
        from nookfm.ui.dialogs.conversion import ConversionDialog

        dlg = ConversionDialog(self._core, initial_sources=initial_paths, parent=self)
        dlg.exec()

    def quick_convert(self, entries: list[FileEntry], target_format: str) -> None:
        """Right-click Convert to: convert immediately with sensible defaults."""
        paths = [e.path for e in entries if not e.is_dir]
        if not paths:
            return
        label = self._core.conversions.QUICK_FORMAT_LABELS.get(target_format, target_format.upper())
        planned: list[tuple[Path, object]] = []
        for src in paths:
            dest = self._core.conversions.quick_target_path(src, target_format)
            policy = "rename"
            if dest.exists():
                dlg_action = self._ask_conflict_now(src, dest)
                if dlg_action == ConflictAction.CANCEL:
                    return
                if dlg_action == ConflictAction.SKIP:
                    continue
                policy = "overwrite" if dlg_action == ConflictAction.REPLACE else "rename"
            planned.append((src, self._core.conversions.quick_options(src, target_format, collision_policy=policy)))
        if not planned:
            self.toast.show_message(f"Nothing converted: every target already existed", "warning")
            return

        produced: list[Path] = []
        failures: list[str] = []

        def _done(rec, res) -> None:
            outputs = list(getattr(res, "outputs", []) or [])
            if rec.status.value == "completed" and outputs:
                produced.extend(outputs)
            elif rec.status.value != "completed":
                failures.append(rec.error or rec.message or "unknown error")
            if len(produced) + len(failures) < len(planned):
                return
            self._schedule_refresh()
            if failures and not produced:
                self.toast.show_message(f"Convert failed: {failures[0]}", "error")
                return
            first = produced[0] if produced else None
            extra = f" ({len(produced)} files)" if len(produced) > 1 else ""
            message = f"Converted {paths[0].name} to {label}{extra}"
            if failures:
                message += f"; {len(failures)} failed"
            self.toast.show_message(
                message,
                "warning" if failures else "success",
                duration_ms=8000,
                action_label="Show",
                action=(lambda p=first: self._reveal_converted(p)) if first is not None else None,
            )

        for src, options in planned:
            self._core.conversions.submit_conversion(src, options, on_done=_done)

    def _ask_conflict_now(self, src: Path, dest: Path) -> ConflictAction:
        from nookfm.ui.dialogs.misc import ConflictDialog

        dlg = ConflictDialog(src, dest, self)
        dlg.exec()
        return dlg.action

    def _reveal_converted(self, path: Path) -> None:
        if path is None:
            return
        self.navigate_to(path.parent)
        QTimer.singleShot(250, lambda: self._select_path(path))

    def _select_path(self, path: Path) -> None:
        model = self.file_area().model
        for row in range(model.rowCount()):
            entry = model.entry_at(row)
            if entry is not None and entry.path == path:
                view = self.file_area()._active_item_view()
                index = model.index(row, 0)
                view.setCurrentIndex(index)
                view.scrollTo(index)
                self.inspector.inspect_entry(entry)
                return

    def convert_folder_contents(self, folder: Path) -> None:
        files = [p for p in folder.iterdir() if p.is_file()][:200]
        self.open_converter(files)

    def calculate_folder_size(self, entry: FileEntry) -> None:
        self.inspector.setVisible(True)
        self.inspector.inspect_entry(entry, immediate=True, uncapped_folder=True)

    def show_properties(self, entry: FileEntry, tab: int = 0) -> None:
        from nookfm.ui.dialogs.properties import PropertiesDialog

        dlg = PropertiesDialog(self._core, entry, initial_tab=tab, parent=self)
        dlg.exec()

    def _show_properties_for_path(self, path: Path) -> None:
        entry = self._core.browser.stat_entry(path)
        if entry:
            self.show_properties(entry)

    def show_hashes(self, entry: FileEntry) -> None:
        self.show_properties(entry, tab=2)

    def open_link_file(self, url: str, *, external: bool | None = None) -> None:
        """A .url file: the Nook browser tab by default, the desktop browser when asked or set so."""
        if external is None:
            external = str(self._core.config.get("browser.link_open", "nook") or "nook") == "external"
        if external or not str(url).lower().startswith(("http://", "https://")):
            self._open_url(url)
        else:
            self.open_web_address(url)

    def open_link_external(self, path: Path) -> None:
        from nookfm.previews.cards import read_link

        info = read_link(path)
        if info is None:
            self.toast.show_message("No address found in that file", "warning")
            return
        self.open_link_file(info.url, external=True)

    def _open_url(self, url: str) -> None:
        """Send a link item's address to the desktop's browser."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if not QDesktopServices.openUrl(QUrl(url)):
            self.toast.show_message(f"Could not open {url}", "warning")

    def create_link_here(self, directory: Path) -> None:
        """New > Link: a shortcut item that opens a web address in the browser."""
        from PySide6.QtWidgets import QInputDialog

        from nookfm.previews.cards import looks_like_url, write_link

        text, ok = QInputDialog.getText(self, "New Link", "Link address (URL):")
        if not ok or not str(text).strip():
            return
        if not looks_like_url(str(text)):
            self.toast.show_message("That does not look like a web address", "warning")
            return
        name, named = QInputDialog.getText(self, "New Link", "Name (optional):", text="")
        try:
            path = write_link(Path(directory), str(text), str(name) if named else "")
        except OSError as exc:
            self.toast.show_message(f"Could not create the link: {exc}", "error")
            return
        self.refresh()
        QTimer.singleShot(150, lambda: self._select_path(path))
        self.toast.show_message(f"Link created: {path.name}", "success")

    def paste_link_if_url(self, dest_dir: Path) -> bool:
        """Ctrl+V with a web address on the clipboard creates a link item here."""
        from PySide6.QtWidgets import QApplication

        from nookfm.previews.cards import looks_like_url, write_link

        app = QApplication.instance()
        text = app.clipboard().text().strip() if app is not None else ""
        if not text or not looks_like_url(text):
            return False
        try:
            path = write_link(Path(dest_dir), text)
        except OSError as exc:
            self.toast.show_message(f"Could not create the link: {exc}", "error")
            return False
        self.refresh()
        self.toast.show_message(f"Link created: {path.name}", "success")
        return True

    def preview_selection(self) -> None:
        """Space: preview the selected file, or the row under the cursor."""
        area = self.file_area()
        entries = area.selected_entries()
        if not entries and hasattr(area, "current_entry"):
            entry = area.current_entry()
            if entry is not None:
                entries = [entry]
        if not entries:
            self.toast.show_message("Select a file to preview", "info")
            return
        self.quick_preview(entries[0])

    def quick_preview(self, entry: FileEntry) -> None:
        from nookfm.ui.dialogs.misc import QuickPreviewDialog

        dlg = QuickPreviewDialog(self._core, entry, self)
        dlg.exec()

    def copy_image_to_clipboard(self, entry: FileEntry) -> None:
        """Put the picture itself on the clipboard so it pastes into chat, docs and editors."""
        from PySide6.QtGui import QGuiApplication, QImage

        image = QImage(str(entry.path))
        if image.isNull():
            self.toast.show_message(f"Could not read {entry.name} as an image", "warning")
            return
        QGuiApplication.clipboard().setImage(image)
        self.toast.show_message(f"Copied image: {entry.name}")

    def copy_text_contents(self, entry: FileEntry) -> None:
        """Put a text file's contents on the clipboard (up to 1 MB)."""
        from nookfm.filesystem.quickinfo import read_text_limited

        text = read_text_limited(entry.path)
        if text is None:
            self.toast.show_message(f"{entry.name} is too large (over 1 MB) or not plain text", "warning")
            return
        self._core.clipboard.copy_text(text)
        self.toast.show_message(f"Copied the text of {entry.name}")

    def copy_video_details(self, entry: FileEntry) -> None:
        """Copy 'resolution, codec, fps, length, size' for a video; ffprobe runs off the UI thread."""
        import threading

        from nookfm.filesystem.quickinfo import video_summary

        name, path = entry.name, entry.path

        def work() -> None:
            safe_emit(self, self._video_details_sig, name, video_summary(path) or "")

        threading.Thread(target=work, name="nookfm-videoinfo", daemon=True).start()

    def _on_video_details(self, name: str, text: str) -> None:
        if not text:
            self.toast.show_message(f"Could not read details of {name} (is ffprobe installed?)", "warning")
            return
        self._core.clipboard.copy_text(f"{name}: {text}")
        self.toast.show_message(f"Copied: {text}")

    def copy_path_text(self, entries: list[FileEntry], full: bool = True) -> None:
        text = "\n".join(str(e.path) if full else e.name for e in entries)
        self._core.clipboard.copy_text(text)

    def _address_bar_url(self, url: str) -> None:
        if bool(self._core.config.get("browser.address_bar_urls", True)):
            self.open_web_address(url)
        else:
            self.toast.show_message("Web addresses in the address bar are turned off (Settings > Files & Folders > Address bar)", "warning")

    def open_web_address(self, url: str) -> None:
        """Open a web address in the built-in tab when enabled and available, else in the default browser."""
        from nookfm.ui import web_tab

        cfg = self._core.config
        if bool(cfg.get("browser.builtin", False)) and not web_tab.webengine_available():
            self.toast.show_message(
                "The built-in browser needs the optional package qt6-webengine (pacman -S qt6-webengine). Opening in your default browser.",
                "warning",
            )
        if bool(cfg.get("browser.builtin", False)) and web_tab.webengine_available():
            if self._web_panel is None:
                web_tab.prepare_for_webengine(MainWindow._all_windows)
                self._web_panel = web_tab.WebBrowserPanel(self._center_box)
                self._web_panel.closed.connect(self._close_web_panel)
                self._web_panel.files_requested.connect(self.show_files_view)
                self._web_panel.tabs_changed.connect(self._sync_web_rail)
                self._web_panel.download_requested.connect(self.open_media_downloader)
                self._web_panel.ads_toggle_requested.connect(self._toggle_ads_for_site)
                self._web_panel.tabs_changed.connect(self._sync_ads_button)
                self._attach_adblocker()
                self._web_panel.btn_download.setVisible(bool(self._core.config.get("browser.downloader", True)))
                self._web_panel.set_block_autoplay(bool(self._core.config.get("browser.block_autoplay", True)))
                self._apply_web_look()
                self._center_layout.insertWidget(1, self._web_panel, 1)
            if self._web_panel.open_url(url):
                self._center_splitter.hide()
                self._web_panel.show()
                self.search_panel.hide()
                self._sync_web_rail()
                return
            self.toast.show_message("The built-in browser could not start. Opening in your default browser.", "warning")
        if not web_tab.open_external(url):
            self.toast.show_message("Could not open the address in your default browser (xdg-open failed)", "error")

    def _attach_adblocker(self) -> None:
        from nookfm.web.blocker import get_adblocker

        blocker = get_adblocker(self._core)
        blocker.enabled = bool(self._core.config.get("browser.adblock", True))
        blocker.attach()
        if self._web_panel is not None:
            self._web_panel.page_factory = lambda parent: blocker.make_page(parent)

    def _sync_ads_button(self) -> None:
        panel = self._web_panel
        if panel is None:
            return
        on = bool(self._core.config.get("browser.adblock", True))
        panel.btn_ads.setVisible(on)
        if not on:
            return
        from nookfm.web import adblock
        from nookfm.web.blocker import get_adblocker

        blocker = get_adblocker(self._core)
        host = adblock.host_of(panel.url_edit.text())
        site_off = blocker.is_allowed(host)
        blocker.enabled = True
        panel.btn_ads.setText("Ads off" if site_off else f"Ads {blocker.blocked}")
        panel.btn_ads.setToolTip(f"Ad blocker is {'off' if site_off else 'on'} for {host or 'this site'}. Click to switch.")

    def _toggle_ads_for_site(self, url: str) -> None:
        from nookfm.web import adblock
        from nookfm.web.blocker import get_adblocker

        host = adblock.host_of(url if "://" in url else "https://" + url)
        if not host:
            return
        now_on = get_adblocker(self._core).toggle_site(host)
        self.toast.show_message(f"Ad blocker {'on' if now_on else 'off'} for {host}. Reloading the page.", "info")
        if self._web_panel is not None:
            self._web_panel._cur_call("reload")
        self._sync_ads_button()

    def open_media_downloader(self, url: str = "") -> None:
        """Download audio or video from a link (web tab button)."""
        if not bool(self._core.config.get("browser.downloader", True)):
            self.toast.show_message("The media downloader is turned off (Settings > Files & Folders > Web tab)", "warning")
            return
        from nookfm.ui.dialogs.media_download import MediaDownloadDialog

        dlg = getattr(self, "_media_dialog", None)
        if dlg is None:
            dlg = MediaDownloadDialog(self, self._core.config, url)
            self._media_dialog = dlg
        elif url:
            dlg.url_edit.setText(url)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _apply_web_look(self) -> None:
        panel = self._web_panel
        if panel is None:
            return
        panel.btn_download.setVisible(bool(self._core.config.get("browser.downloader", True)))
        self._sync_ads_button()
        mode = str(self._core.config.get("browser.page_theme", "auto") or "auto")
        from nookfm.design.parts import theme_is_dark

        panel.set_page_dark(mode == "dark" or (mode == "auto" and theme_is_dark(self._core.config)))
        try:
            panel.apply_theme(self._core.themes.current_tokens())
        except Exception:
            pass

    def show_files_view(self) -> None:
        """Leave the web view for the files. The web tabs stay open."""
        if self._web_panel is not None and self._web_panel.isVisible():
            self._web_panel.hide()
            self._center_splitter.show()
        self._sync_web_rail()

    def _sync_web_rail(self) -> None:
        """List the web tabs in the sidebar tab list, next to the folder tabs."""
        panel = self._web_panel
        if panel is None:
            self.vertical_tabs.set_web_tabs([], -1)
            return
        panel.set_top_strip(self.vertical_tabs.isHidden())
        shown = not panel.isHidden()
        self.vertical_tabs.set_web_tabs(panel.web_tabs(), panel.current_index() if shown else -1)

    def _on_web_rail_selected(self, idx: int) -> None:
        panel = self._web_panel
        if panel is None:
            return
        panel.select_tab(idx)
        self._center_splitter.hide()
        panel.show()
        self.search_panel.hide()
        self._sync_web_rail()

    def _on_web_rail_close(self, idx: int) -> None:
        if self._web_panel is not None:
            self._web_panel.close_tab(idx)

    def toggle_web_view(self) -> None:
        """Ctrl+Shift+B: switch between the files and the open web tabs."""
        panel = self._web_panel
        if panel is not None and panel.isVisible():
            self.show_files_view()
        elif panel is not None and panel.tab_count() > 0:
            self._center_splitter.hide()
            panel.show()
            self.search_panel.hide()
            self._sync_web_rail()
        else:
            self.toast.show_message("No web tab is open. Type a web address in the address bar to open one.", "info")

    def _close_web_panel(self) -> None:
        if self._web_panel is not None:
            self._web_panel.hide()
            self._web_panel.close_all()
        self._center_splitter.show()
        self._sync_web_rail()

    def toggle_search(self) -> None:
        if self.search_panel.isVisible():
            self.search_panel._close()
        else:
            self.search_panel.open_and_focus(self.current_dir())

    def search_inside(self, directory: Path) -> None:
        self.search_panel.open_and_focus(directory)

    def open_zoxide_jump(self) -> None:
        from nookfm.ui.dialogs.zoxide_dialog import ZoxideQuickJumpDialog

        dlg = ZoxideQuickJumpDialog(self._core, self)
        dlg.directory_selected.connect(self.navigate_to)
        dlg.exec()

    def open_settings(self) -> None:
        dlg = SettingsWindow(self._core, self)
        dlg.exec()
        try:
            from nookfm.ui.icons import apply_from_config

            apply_from_config(self._core.config)
            try:
                self.apply_sidebar_side()
                self.sidebar.rebuild()
            except Exception:
                pass
            try:
                self.toolbar.apply_pack_icons()
            except Exception:
                pass
            self.refresh()
        except Exception:
            pass

    def _run_overview_builtin_action(self, action_id: str, paths: list[Path]) -> None:
        entries = [e for p in paths if (e := self._core.browser.stat_entry(p)) is not None]
        if action_id == "rename" and entries:
            self.rename_entry(entries[0])
        elif action_id == "duplicate" and entries:
            self.duplicate_entries(entries)
        elif action_id == "compress_zip" and entries:
            self.compress_entries(entries, "zip")
        elif action_id == "extract_here" and entries:
            self.extract_archive_here(entries[0].path, self.current_dir())
        elif action_id == "batch":
            self.open_batch_actions(paths)
        elif action_id == "terminal":
            target = paths[0] if (paths and paths[0].is_dir()) else self.current_dir()
            self.open_terminal(target)
        elif action_id == "copy_path" and paths:
            self._core.clipboard.copy_text("\n".join(str(p) for p in paths))
            self.toast.show_message(f"Copied {len(paths)} path(s)", "info")
        elif action_id == "perm_delete" and entries:
            self.delete_entries(entries)

    def _run_overview_custom_action(self, name: str, paths: list[Path]) -> None:
        """A user-defined custom action (Settings > Custom actions) pinned to the right panel."""
        from nookfm.core.custom_actions import load_actions

        action = next((a for a in load_actions(self._core.config) if a.name == name), None)
        entries = [e for p in paths if (e := self._core.browser.stat_entry(p)) is not None]
        if action is None:
            self.toast.show_message(f"Custom action not found: {name}", "error")
        elif entries:
            self.run_custom_action(action, entries)

    def _run_overview_custom_command(self, sc: dict, paths: list[Path]) -> None:
        cmd = str(sc.get("command", "") or "").strip()
        if not cmd:
            return
        pref_term = str(self._core.config.get("general.preferred_terminal", "auto"))
        ok = self._core.mime.run_custom_command(
            cmd,
            working_dir=self.current_dir(),
            selected_paths=paths,
            run_in_terminal=bool(sc.get("run_in_terminal", False)),
            preferred_terminal=pref_term,
        )
        if ok:
            self.toast.show_message(f"Ran Overview shortcut: {sc.get('label', cmd)}", "info")
        else:
            self.toast.show_message(f"Failed to launch command: {cmd}", "error")

    def select_all(self) -> None:
        self.file_area().select_all()

    def invert_selection(self) -> None:
        self.file_area().invert_selection()

    def compare_files(self, entries: list[FileEntry]) -> None:
        if len(entries) != 2 or any(e.is_dir for e in entries):
            self.toast.show_message("Select exactly two files to compare", "warning")
            return
        from nookfm.ui.dialogs.compare import CompareDialog

        CompareDialog(entries[0].path, entries[1].path, self).exec()

    def find_duplicates(self, directory: Path) -> None:
        if not bool(self._core.config.get("files.duplicate_finder", True)):
            self.toast.show_message("The duplicate finder is switched off in Settings", "warning")
            return
        from nookfm.ui.dialogs.duplicates import DuplicatesDialog

        dlg = DuplicatesDialog(Path(directory), self.trash_paths, self)
        dlg.show()

    def show_disk_usage(self, directory: Path) -> None:
        if not bool(self._core.config.get("files.disk_usage", True)):
            self.toast.show_message("Disk Usage is switched off in Settings", "warning")
            return
        from nookfm.ui.dialogs.diskusage import DiskUsageDialog

        dlg = DiskUsageDialog(Path(directory), self.navigate_to, self.trash_paths, self)
        dlg.show()

    def select_by_pattern(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(
            self,
            "Select by Pattern",
            "Select names matching (for example *.png or IMG_20??*). Separate several with spaces:",
        )
        if not ok or not text.strip():
            return
        count = self.file_area().select_by_pattern(text)
        self.toast.show_message(f"Selected {count} item{'s' if count != 1 else ''}" if count else "Nothing matches that pattern")

    def cleanup_before_quit(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        mark_destroyed(self)
        clear_focus_safely(self)
        for timer_name in ("_ui_timer", "_zen_hide_timer"):
            tmr = getattr(self, timer_name, None)
            if tmr is not None:
                try:
                    tmr.stop()
                except Exception:
                    pass
        for unsub in list(self._event_unsubs):
            try:
                unsub()
            except Exception:
                pass
        self._event_unsubs.clear()
        keep_music = (
            not bool(self._core.config.get("music.stop_on_close", True))
            and bool(self._core.config.get("general.background_mode", False))
            and not getattr(MainWindow, "_quitting", False)
        )
        if keep_music and self.music_bar is not None:
            MainWindow._kept_music_bars.append(self.music_bar)
        for child_name in ("terminal_panel", "music_bar", "inspector", "sidebar", "_primary_pane", "_secondary_pane", "search_panel"):
            ch = getattr(self, child_name, None)
            if child_name == "music_bar" and keep_music:
                continue
            if ch is not None and hasattr(ch, "cleanup"):
                try:
                    ch.cleanup()
                except Exception:
                    pass
        for spring_owner in (
            getattr(self.toolbar, "breadcrumbs", None),
            self.tab_bar,
            self.vertical_tabs,
        ):
            ctrl = getattr(spring_owner, "_spring_hover", None)
            if ctrl is not None and hasattr(ctrl, "cleanup"):
                try:
                    ctrl.cleanup()
                except Exception:
                    pass

    def closeEvent(self, event) -> None:
        clear_focus_safely(self)
        try:
            self._remember_folder_state()
            self._core.config.set(
                "general.window_geometry",
                bytes(self.saveGeometry().toBase64()).decode("ascii"),
                save=False,
            )
            self._core.config.set("general.last_location", str(self.current_dir()), save=False)
            tab_paths = [t.state.path for t in self._tabs_data]
            self._core.save_session(
                tab_paths,
                max(0, self.tab_bar.currentIndex()),
                split_enabled=self._split_enabled,
                split_orientation=self._split_orientation,
                secondary_path=self._secondary_session.state.path,
                active_pane=self._active_pane_id,
            )
            sizes = self.splitter.sizes()
            if len(sizes) == 3:
                if self.sidebar.isVisible() and sizes[0] >= 150:
                    self._core.config.set("sidebars.left_width", sizes[0], save=False)
                if self.inspector.isVisible() and sizes[2] >= 200:
                    self._core.config.set("sidebars.right_width", sizes[2], save=False)
                self._core.config.save()
        except Exception:
            pass
        self.cleanup_before_quit()
        if self in MainWindow._all_windows:
            MainWindow._all_windows.remove(self)
        if not MainWindow._all_windows:
            self._core.shutdown()
        super().closeEvent(event)
