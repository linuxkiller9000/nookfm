"""Global keyboard shortcut manager and nice-l modal hotkey overlay for NookFM."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable, Optional

from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed
from nookfm.ui.glyphs import glyph


@dataclass(frozen=True)
class ShortcutSpec:
    action_id: str
    category: str
    label: str
    description: str
    default_sequence: str


@dataclass(frozen=True)
class ResolvedShortcut:
    action_id: str
    category: str
    label: str
    description: str
    sequence: str
    is_plugin: bool = False


SHORTCUT_CATALOG: tuple[ShortcutSpec, ...] = (
    ShortcutSpec("quick_filter", "Navigation", "Quick Filter This Folder", "Narrow the current view by name as you type, without running a search", DEFAULT_SHORTCUTS["quick_filter"]),
    ShortcutSpec("zoxide_jump", "Navigation", "Zoxide Quick Jump", "Jump to frecent directories via native zoxide index", DEFAULT_SHORTCUTS["zoxide_jump"]),
    ShortcutSpec("focus_location", "Navigation", "Focus Location Bar", "Switch to editable path bar or type z:<query>", DEFAULT_SHORTCUTS["focus_location"]),
    ShortcutSpec("back", "Navigation", "Back", "Go back in current tab history", DEFAULT_SHORTCUTS["back"]),
    ShortcutSpec("forward", "Navigation", "Forward", "Go forward in current tab history", DEFAULT_SHORTCUTS["forward"]),
    ShortcutSpec("up", "Navigation", "Parent Directory", "Navigate up to parent folder", DEFAULT_SHORTCUTS["up"]),
    ShortcutSpec("new_tab", "Navigation", "New Tab", "Open current folder in a new browser tab", DEFAULT_SHORTCUTS["new_tab"]),
    ShortcutSpec("close_tab", "Navigation", "Close Tab", "Close active tab (if unpinned)", DEFAULT_SHORTCUTS["close_tab"]),
    ShortcutSpec("new_window", "Navigation", "New Window", "Open current directory in a new NookFM window", DEFAULT_SHORTCUTS["new_window"]),
    ShortcutSpec("toggle_split", "Navigation", "Toggle Split View", "Show or hide dual-pane Split View workspace", DEFAULT_SHORTCUTS["toggle_split"]),
    ShortcutSpec("toggle_split_alt", "Navigation", "Toggle Split View (Alt)", "Alternate shortcut to toggle dual-pane Split View", DEFAULT_SHORTCUTS["toggle_split_alt"]),
    ShortcutSpec("toggle_inspector", "View & Preview", "Toggle Side Panel", "Show or hide the right side panel: preview, details and git changes", DEFAULT_SHORTCUTS["toggle_inspector"]),
    ShortcutSpec("switch_pane", "Navigation", "Switch Active Split Pane", "Move keyboard focus between primary and secondary Split View panes", DEFAULT_SHORTCUTS["switch_pane"]),
    ShortcutSpec("swap_panes", "Navigation", "Swap Split Panes", "Swap directories and views between left/right or top/bottom panes", DEFAULT_SHORTCUTS["swap_panes"]),
    ShortcutSpec("search_alt", "Search & Filter", "s-search (Primary)", "Toggle async fd + ripgrep search drawer", DEFAULT_SHORTCUTS["search_alt"]),
    ShortcutSpec("search", "Search & Filter", "s-search (Alt)", "Toggle s-search filename & content drawer", DEFAULT_SHORTCUTS["search"]),
    ShortcutSpec("toggle_hidden", "View & Preview", "Toggle Hidden Files", "Show or hide dotfiles in file views", DEFAULT_SHORTCUTS["toggle_hidden"]),
    ShortcutSpec("quick_preview", "View & Preview", "Preview (Space)", "Open quick preview modal with hardware-accelerated ffmpeg thumbnails / text / PDF", DEFAULT_SHORTCUTS["quick_preview"]),
    ShortcutSpec("refresh", "View & Preview", "Refresh View", "Reload current directory listing", DEFAULT_SHORTCUTS["refresh"]),
    ShortcutSpec("refresh_alt", "View & Preview", "Refresh View (F5)", "Reload current directory listing", DEFAULT_SHORTCUTS["refresh_alt"]),
    ShortcutSpec("properties", "View & Preview", "Properties & Permissions", "Open POSIX permissions, metadata & hashes", DEFAULT_SHORTCUTS["properties"]),
    ShortcutSpec("copy", "Files & Operations", "Copy", "Copy selected items to clipboard", DEFAULT_SHORTCUTS["copy"]),
    ShortcutSpec("cut", "Files & Operations", "Cut", "Mark selected items to move on paste", DEFAULT_SHORTCUTS["cut"]),
    ShortcutSpec("paste", "Files & Operations", "Paste", "Paste clipboard items into current directory", DEFAULT_SHORTCUTS["paste"]),
    ShortcutSpec("undo", "Files & Operations", "Undo", "Undo the last rename, move, copy, trash or create", DEFAULT_SHORTCUTS["undo"]),
    ShortcutSpec("select_all", "Files & Operations", "Select All", "Select all items in active file view", DEFAULT_SHORTCUTS["select_all"]),
    ShortcutSpec("select_pattern", "Files & Operations", "Select by Pattern", "Select (or add to the selection) every item whose name matches a pattern such as *.png", DEFAULT_SHORTCUTS["select_pattern"]),
    ShortcutSpec("new_folder", "Files & Operations", "New Folder", "Create a new directory here", DEFAULT_SHORTCUTS["new_folder"]),
    ShortcutSpec("rename", "Files & Operations", "Rename", "Rename selected file or folder", DEFAULT_SHORTCUTS["rename"]),
    ShortcutSpec("trash", "Files & Operations", "Move to Trash", "Move selected items to FreeDesktop Trash", DEFAULT_SHORTCUTS["trash"]),
    ShortcutSpec("permanent_delete", "Files & Operations", "Permanent Delete", "Bypass Trash and delete permanently", DEFAULT_SHORTCUTS["permanent_delete"]),
    ShortcutSpec("open_converter", "Tools & System", "Open ffc Converter", "Launch Universal Offline Conversion Center", DEFAULT_SHORTCUTS["open_converter"]),
    ShortcutSpec("batch_actions", "Files & Operations", "Batch Actions Dialog", "Bulk rename, move, copy, symlink & chmod multiple files", DEFAULT_SHORTCUTS["batch_actions"]),
    ShortcutSpec("open_terminal", "Tools & System", "Open Terminal", "Launch XFCE/Wayland terminal in current folder", DEFAULT_SHORTCUTS["open_terminal"]),
    ShortcutSpec("open_settings", "Tools & System", "Settings Center", "Open NookFM preferences and nice-l themes", DEFAULT_SHORTCUTS["open_settings"]),
    ShortcutSpec("toggle_terminal", "Tools & System", "Embedded Terminal", "Show or hide the terminal panel in the current folder", DEFAULT_SHORTCUTS["toggle_terminal"]),
    ShortcutSpec("toggle_web", "Tools & System", "Files / Web", "Switch between the files and the open web tabs", DEFAULT_SHORTCUTS["toggle_web"]),
    ShortcutSpec("git_repos", "Tools & System", "Repositories", "List every repository by name, and clone a new one", DEFAULT_SHORTCUTS["git_repos"]),
    ShortcutSpec("connect_server", "Tools & System", "Connect to Server", "Open an SFTP or SMB server as a folder", DEFAULT_SHORTCUTS["connect_server"]),
    ShortcutSpec("git_manager", "Tools & System", "Git Manager", "Open the repository panel for this folder: changes, history, branches", DEFAULT_SHORTCUTS["git_manager"]),
    ShortcutSpec("command_palette", "Tools & System", "Command Palette", "One box for every action, settings page and view", DEFAULT_SHORTCUTS["command_palette"]),
    ShortcutSpec("layout_editor", "Tools & System", "Layout Editor", "Outline the window's parts, resize them, and save, export or reset the arrangement", DEFAULT_SHORTCUTS["layout_editor"]),
    ShortcutSpec("shortcut_overlay", "Tools & System", "Keyboard Shortcut Overlay", "Show this modal hotkey reference overlay (also ?, F1)", DEFAULT_SHORTCUTS["shortcut_overlay"]),
)


def detect_desktop_environment_label() -> str:
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").strip()
    session = os.environ.get("XDG_SESSION_TYPE", "").strip().upper()
    if os.environ.get("WAYLAND_DISPLAY") and not session:
        session = "WAYLAND"
    elif os.environ.get("DISPLAY") and not session:
        session = "X11"
    parts = [p for p in (desktop or "Arch Linux", session or "Desktop") if p]
    return " · ".join(parts)


def resolve_shortcuts(
    configured: Optional[dict[str, str]] = None,
    plugin_shortcuts: Optional[list[tuple[str, str, str, Callable]]] = None,
) -> list[ResolvedShortcut]:
    """Merge configured key sequences and plugin shortcuts with the structured catalog."""
    sc_map = dict(DEFAULT_SHORTCUTS)
    if configured:
        sc_map.update(configured)

    resolved: list[ResolvedShortcut] = []
    known_ids = set()
    for spec in SHORTCUT_CATALOG:
        known_ids.add(spec.action_id)
        seq = str(sc_map.get(spec.action_id, spec.default_sequence) or "").strip()
        resolved.append(
            ResolvedShortcut(
                action_id=spec.action_id,
                category=spec.category,
                label=spec.label,
                description=spec.description,
                sequence=seq,
            )
        )

    for action_id, seq in sc_map.items():
        if action_id not in known_ids and seq:
            resolved.append(
                ResolvedShortcut(
                    action_id=action_id,
                    category="Custom",
                    label=action_id.replace("_", " ").title(),
                    description="Custom user binding",
                    sequence=str(seq).strip(),
                )
            )

    if plugin_shortcuts:
        for pid, seq, desc, _cb in plugin_shortcuts:
            if seq:
                resolved.append(
                    ResolvedShortcut(
                        action_id=f"plugin:{pid}:{seq}",
                        category="Plugins",
                        label=desc or pid,
                        description=f"Plugin action ({pid})",
                        sequence=str(seq).strip(),
                        is_plugin=True,
                    )
                )
    return resolved


def create_global_shortcut_manager_qt():
    """Return PySide6 GlobalShortcutManager and ShortcutOverlayModal classes lazily."""
    from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
    from PySide6.QtGui import QKeySequence, QShortcut
    from PySide6.QtWidgets import (
        QAbstractSpinBox,
        QApplication,
        QComboBox,
        QDialog,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )

    class ShortcutOverlayModal(QDialog):
        """Translucent-dimmed nice-l modal overlay listing all active NookFM hotkeys."""

        action_triggered = Signal(str)

        def __init__(
            self,
            shortcuts: list[ResolvedShortcut],
            theme_tokens: Any,
            on_invoke: Optional[Callable[[str], None]] = None,
            parent: QWidget | None = None,
        ) -> None:
            super().__init__(parent)
            mark_alive(self)
            self._shortcuts = shortcuts
            self._tokens = theme_tokens
            self._on_invoke = on_invoke
            c = theme_tokens.colors
            r = theme_tokens.radii

            self.setWindowTitle("NookFM Keyboard Shortcuts")
            self.setModal(True)
            self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
            self.resize(780, 520)

            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)

            card = QFrame(self)
            card.setObjectName("Card")
            card.setStyleSheet(
                f"QFrame#Card {{ background-color: {c.bg_surface}; border: 1px solid {c.border_strong}; border-radius: {r.xl}px; }}"
            )
            outer.addWidget(card)

            lay = QVBoxLayout(card)
            lay.setContentsMargins(18, 16, 18, 14)
            lay.setSpacing(10)

            # Header
            head = QHBoxLayout()
            title_box = QVBoxLayout()
            title_box.setSpacing(2)
            title = QLabel("Keyboard Shortcuts")
            title.setStyleSheet(f"font-size: 13pt; font-weight: 700; color: {c.text_primary};")
            sub = QLabel(f"Environment: {detect_desktop_environment_label()}  ·  Theme: {theme_tokens.name}")
            sub.setStyleSheet(f"font-size: 8.5pt; color: {c.text_muted};")
            title_box.addWidget(title)
            title_box.addWidget(sub)

            btn_close = QPushButton(f"Esc  {glyph('close', 'x')}")
            btn_close.setObjectName("GhostButton")
            btn_close.clicked.connect(self.reject)
            head.addLayout(title_box, 1)
            head.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignTop)
            lay.addLayout(head)

            # Live filter bar
            self._filter_edit = QLineEdit()
            self._filter_edit.setPlaceholderText("Filter hotkeys or commands (e.g. Ctrl+J, Ctrl+S, archive, mpv)...")
            self._filter_edit.textChanged.connect(self._rebuild_rows)
            lay.addWidget(self._filter_edit)

            # Scrollable categorized hotkey grid
            self._scroll = QScrollArea()
            self._scroll.setWidgetResizable(True)
            self._scroll.setFrameShape(QFrame.Shape.NoFrame)
            self._body_host = QWidget()
            self._body_lay = QVBoxLayout(self._body_host)
            self._body_lay.setContentsMargins(0, 4, 4, 4)
            self._body_lay.setSpacing(12)
            self._scroll.setWidget(self._body_host)
            lay.addWidget(self._scroll, 1)

            footer = QHBoxLayout()
            hint = QLabel("Tip: Click any shortcut row to run it now · Edit bindings in Settings (Ctrl+,)")
            hint.setObjectName("MutedLabel")
            hint.setStyleSheet("font-size: 8.5pt;")
            footer.addWidget(hint, 1)
            lay.addLayout(footer)

            self._rebuild_rows("")

        def showEvent(self, event) -> None:
            super().showEvent(event)
            QTimer.singleShot(0, self._focus_filter)

        def _focus_filter(self) -> None:
            if is_qt_valid(self) and is_qt_valid(self._filter_edit) and self.isVisible():
                self._filter_edit.setFocus()

        def _rebuild_rows(self, query: str) -> None:
            if not is_qt_valid(self) or not is_qt_valid(self._body_host):
                return
            clear_focus_safely(self._body_host)
            while self._body_lay.count():
                item = self._body_lay.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()

            c = self._tokens.colors
            r = self._tokens.radii
            q = query.strip().lower()

            grouped: dict[str, list[ResolvedShortcut]] = {}
            for sc in self._shortcuts:
                if not sc.sequence:
                    continue
                hay = f"{sc.category} {sc.label} {sc.description} {sc.sequence}".lower()
                if q and q not in hay:
                    continue
                grouped.setdefault(sc.category, []).append(sc)

            if not grouped:
                empty = QLabel("No shortcuts match your filter.")
                empty.setObjectName("MutedLabel")
                empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self._body_lay.addWidget(empty)
                self._body_lay.addStretch(1)
                return

            for cat, items in grouped.items():
                sec_lbl = QLabel(cat.upper())
                sec_lbl.setStyleSheet(f"font-size: 8pt; font-weight: 700; letter-spacing: 0.7px; color: {c.accent};")
                self._body_lay.addWidget(sec_lbl)

                grid_host = QWidget()
                grid = QGridLayout(grid_host)
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setHorizontalSpacing(10)
                grid.setVerticalSpacing(6)

                for idx, sc in enumerate(items):
                    row_btn = QPushButton()
                    row_btn.setObjectName("GhostButton")
                    row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    row_btn.setStyleSheet(
                        f"QPushButton#GhostButton {{ background-color: {c.bg_window}; border: 1px solid {c.border_subtle}; border-radius: {r.md}px; padding: 6px 8px; text-align: left; }}"
                        f"QPushButton#GhostButton:hover {{ background-color: {c.bg_hover}; border-color: {c.accent}; }}"
                    )
                    rlay = QHBoxLayout(row_btn)
                    rlay.setContentsMargins(6, 4, 6, 4)
                    rlay.setSpacing(8)

                    text_col = QVBoxLayout()
                    text_col.setSpacing(1)
                    name_lbl = QLabel(sc.label)
                    name_lbl.setStyleSheet(f"font-weight: 600; color: {c.text_primary}; font-size: 9pt;")
                    desc_lbl = QLabel(sc.description)
                    desc_lbl.setStyleSheet(f"color: {c.text_muted}; font-size: 8pt;")
                    desc_lbl.setWordWrap(True)
                    text_col.addWidget(name_lbl)
                    text_col.addWidget(desc_lbl)

                    key_pill = QLabel(sc.sequence)
                    key_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    key_pill.setStyleSheet(
                        f"background-color: {c.bg_elevated}; color: {c.accent}; border: 1px solid {c.border_strong}; "
                        f"border-radius: {r.sm}px; padding: 3px 7px; font-family: monospace; font-size: 8.5pt; font-weight: 700;"
                    )

                    rlay.addLayout(text_col, 1)
                    rlay.addWidget(key_pill, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    row_btn.setMinimumHeight(46)
                    row_btn.clicked.connect(lambda _=False, aid=sc.action_id: self._invoke(aid))
                    grid.addWidget(row_btn, idx // 2, idx % 2)

                self._body_lay.addWidget(grid_host)

            self._body_lay.addStretch(1)

        def _invoke(self, action_id: str) -> None:
            cb = self._on_invoke
            self.accept()
            self.action_triggered.emit(action_id)
            if cb is not None:
                QTimer.singleShot(0, lambda aid=action_id, fn=cb: fn(aid))

        def done(self, result: int) -> None:
            mark_destroyed(self)
            clear_focus_safely(self)
            super().done(result)

        def keyPressEvent(self, event) -> None:
            if event.key() == Qt.Key.Key_Escape:
                self.reject()
                return
            super().keyPressEvent(event)

    class GlobalShortcutManager(QObject):
        """Registers global window shortcuts and handles the modal hotkey overlay."""

        def __init__(self, window: QWidget, core: Any, action_map: dict[str, Callable[[], Any]]) -> None:
            super().__init__(window)
            mark_alive(self)
            self._window = window
            self._core = core
            self._actions = dict(action_map)
            self._qshortcuts: list[QShortcut] = []
            self._overlay: Optional[ShortcutOverlayModal] = None
            window.installEventFilter(self)

        def update_actions(self, action_map: dict[str, Callable[[], Any]]) -> None:
            self._actions = dict(action_map)
            self.rebind()

        def rebind(self) -> None:
            if not is_qt_valid(self) or not is_qt_valid(self._window):
                return
            for sc in self._qshortcuts:
                try:
                    sc.setEnabled(False)
                    sc.setParent(None)
                    sc.deleteLater()
                except RuntimeError:
                    pass
            self._qshortcuts.clear()

            sc_map = dict(DEFAULT_SHORTCUTS)
            sc_map.update(self._core.config.get("shortcuts", {}) or {})

            for action_id, fn in self._actions.items():
                seq = str(sc_map.get(action_id, "") or "").strip()
                if not seq:
                    continue
                qsc = QShortcut(QKeySequence(seq), self._window)
                qsc.setContext(Qt.ShortcutContext.WindowShortcut)
                def _run(_fn=fn, _seq=seq) -> None:
                    toast = getattr(self._window, "toast", None)
                    if toast is not None and hasattr(toast, "note_shortcut"):
                        toast.shortcut_hint_enabled = bool(
                            self._core.config.get("design.toast_shows_shortcut", False)
                        )
                        toast.note_shortcut(_seq)
                    _fn()

                qsc.activated.connect(_run)
                self._qshortcuts.append(qsc)

            # Secondary global overlay shortcuts (F1 always opens overlay)
            f1 = QShortcut(QKeySequence("F1"), self._window)
            f1.setContext(Qt.ShortcutContext.WindowShortcut)
            f1.activated.connect(self.toggle_overlay)
            self._qshortcuts.append(f1)

            for _, seq, _, cb in self._core.plugins.shortcuts():
                qsc = QShortcut(QKeySequence(seq), self._window)
                qsc.setContext(Qt.ShortcutContext.WindowShortcut)
                qsc.activated.connect(cb)
                self._qshortcuts.append(qsc)

        def trigger(self, action_id: str) -> bool:
            """Run an action by id, the way its key would."""
            fn = self._actions.get(action_id)
            if fn is None:
                return False
            try:
                fn()
            except Exception:
                return False
            return True

        def resolved_shortcuts(self) -> list[ResolvedShortcut]:
            return resolve_shortcuts(
                configured=self._core.config.get("shortcuts", {}) or {},
                plugin_shortcuts=self._core.plugins.shortcuts(),
            )

        def toggle_overlay(self) -> None:
            if self._overlay is not None and is_qt_valid(self._overlay) and self._overlay.isVisible():
                self._overlay.reject()
                return
            self.show_overlay()

        def show_overlay(self) -> None:
            if not is_qt_valid(self) or not is_qt_valid(self._window):
                return
            tokens = self._core.themes.current_tokens()

            def _invoke(action_id: str) -> None:
                if not is_qt_valid(self) or not is_qt_valid(self._window):
                    return
                if action_id.startswith("plugin:"):
                    for pid, seq, _d, cb in self._core.plugins.shortcuts():
                        if action_id == f"plugin:{pid}:{seq}":
                            cb()
                            return
                    return
                fn = self._actions.get(action_id)
                if fn is not None:
                    fn()

            dlg = ShortcutOverlayModal(
                self.resolved_shortcuts(),
                tokens,
                on_invoke=_invoke,
                parent=self._window,
            )
            self._overlay = dlg
            try:
                dlg.exec()
            finally:
                self._overlay = None

        def eventFilter(self, watched: QObject, event: QEvent) -> bool:
            if not is_qt_valid(self) or not is_qt_valid(self._window):
                return False
            if watched is self._window and event.type() == QEvent.Type.KeyPress:
                # Allow pressing '?' anywhere outside editable inputs to pop up hotkeys
                key_ev = event  # type: ignore[assignment]
                if getattr(key_ev, "text", lambda: "")() == "?":
                    fw = QApplication.focusWidget()
                    if not isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)):
                        self.toggle_overlay()
                        return True
            return super().eventFilter(watched, event)

    return GlobalShortcutManager, ShortcutOverlayModal
