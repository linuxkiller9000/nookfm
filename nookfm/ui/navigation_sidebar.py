"""Left Navigation Sidebar: XDG Places, Library, Bookmarks (D&D), Devices, Custom Shortcuts."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import format_size
from nookfm.filesystem.mounts import MountDevice
from nookfm.navigation.bookmarks import BookmarkItem
from nookfm.ui.dnd import (
    can_drop_onto_directory,
    can_spring_hover_directory,
    create_spring_hover_controller_qt,
    extract_local_paths_from_mime,
    resolve_drop_operation,
)
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit
from nookfm.ui.glyphs import glyph
from nookfm.ui.icons import named_icon

_SpringHoverController = create_spring_hover_controller_qt()

ROLE_BOOKMARK_ITEM = Qt.ItemDataRole.UserRole + 1


class _AddShortcutDialog(QDialog):
    """Add or edit a left-sidebar Custom Shortcut (File/Folder Path or Custom Command)."""

    def __init__(self, existing: Optional[BookmarkItem] = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Custom Shortcut" if existing else "Add Custom Shortcut")
        self.resize(450, 230)

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.type_combo = QComboBox()
        self.type_combo.addItem("Custom Command", "command")
        self.type_combo.addItem("File or Folder Path", "path")

        self.name_edit = QLineEdit(existing.name if existing else "")
        self.name_edit.setPlaceholderText("e.g. Open btop, Git Status, Projects...")

        target_row = QHBoxLayout()
        initial_target = (existing.command if existing.item_type == "command" else existing.path) if existing else ""
        self.target_edit = QLineEdit(initial_target)
        self.btn_browse = QPushButton("Browse...")
        self.btn_browse.clicked.connect(self._browse_path)
        target_row.addWidget(self.target_edit, 1)
        target_row.addWidget(self.btn_browse)

        self.cwd_edit = QLineEdit(existing.working_dir if existing else "")
        self.cwd_edit.setPlaceholderText("Optional (defaults to active folder)")
        self.term_cb = QCheckBox("Run inside terminal emulator")
        self.term_cb.setChecked(bool(existing.run_in_terminal) if existing else False)

        self._hint = QLabel("Placeholders for commands: {dir} = active folder, {file} = selected item, {files} = all selected")
        self._hint.setObjectName("MutedLabel")
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet("font-size: 8pt;")

        form.addRow("Type:", self.type_combo)
        form.addRow("Label:", self.name_edit)
        form.addRow("Command / Path:", target_row)
        form.addRow("Working Dir:", self.cwd_edit)
        form.addRow("", self.term_cb)
        lay.addLayout(form)
        lay.addWidget(self._hint)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        if existing and existing.item_type == "path":
            self.type_combo.setCurrentIndex(1)
        else:
            self.type_combo.setCurrentIndex(0)
        self.type_combo.currentIndexChanged.connect(self._sync_mode)
        self._sync_mode()

    def _sync_mode(self) -> None:
        is_cmd = self.type_combo.currentData() == "command"
        self.btn_browse.setVisible(not is_cmd)
        self.cwd_edit.setEnabled(is_cmd)
        self.term_cb.setEnabled(is_cmd)
        self._hint.setVisible(is_cmd)
        self.target_edit.setPlaceholderText(
            "e.g. htop, kitty -e btop, git status && read" if is_cmd else "e.g. ~/Documents or ~/notes.md"
        )

    def _browse_path(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, "Choose File (or cancel to pick folder)", str(Path.home()))
        if not chosen:
            chosen = QFileDialog.getExistingDirectory(self, "Choose Folder", str(Path.home()))
        if chosen:
            self.target_edit.setText(chosen)
            if not self.name_edit.text().strip():
                self.name_edit.setText(Path(chosen).name or chosen)

    def done(self, result: int) -> None:
        clear_focus_safely(self)
        super().done(result)


class _SidebarDropButton(QPushButton):
    dropped_paths = Signal(list, object)
    drag_hovered = Signal()
    drag_left = Signal()

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self.drag_hovered.emit()
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self.drag_hovered.emit()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self.drag_left.emit()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.drag_left.emit()
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            self.dropped_paths.emit(paths, QApplication.keyboardModifiers())
            event.acceptProposedAction()


RAIL_WIDTH = 40  # default; settings: sidebars.rail_width, sidebars.rail_icon_size
RAIL_ICON = 18


def rail_width(config) -> int:
    try:
        return max(32, min(72, int(config.get("sidebars.rail_width", RAIL_WIDTH))))
    except Exception:
        return RAIL_WIDTH


def rail_icon_size(config) -> int:
    try:
        return max(14, min(28, int(config.get("sidebars.rail_icon_size", RAIL_ICON))))
    except Exception:
        return RAIL_ICON
RAIL_ROLE = Qt.ItemDataRole.UserRole + 77


class _CollapsibleSection(QWidget):
    toggled = Signal(str, bool)

    def __init__(self, section_id: str, title: str, collapsed: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.section_id = section_id
        self._collapsed = collapsed
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(2)

        # Thin divider, only shown by the icons-only rail
        self.divider = QFrame()
        self.divider.setFixedHeight(1)
        self.divider.setStyleSheet("background-color: rgba(128,128,128,70); border: none;")
        self.divider.hide()
        layout.addWidget(self.divider)

        self._title = title
        self._label_text = title.upper().replace("&", "&&")
        self.header_btn = QPushButton(f"{'▸' if collapsed else '▾'}  {self._label_text}")
        self.header_btn.setProperty("section_id", section_id)
        self.header_btn.setObjectName("GhostButton")
        self.header_btn.setStyleSheet("text-align: left; font-size: 8pt; font-weight: 700; letter-spacing: 0.5px;")
        self.header_btn.clicked.connect(self.toggle)
        layout.addWidget(self.header_btn)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(2, 0, 2, 2)
        self.body_layout.setSpacing(1)
        self.body.setVisible(not collapsed)
        layout.addWidget(self.body)

    def toggle(self) -> None:
        self._collapsed = not self._collapsed
        self.body.setVisible(not self._collapsed)
        self.header_btn.setText(f"{'▸' if self._collapsed else '▾'}  {self._label_text}")
        self.toggled.emit(self.section_id, self._collapsed)


class BookmarkDropList(QListWidget):
    """QListWidget accepting drops onto existing folder items (move/copy), empty area (pin), and reordering."""

    folder_dropped = Signal(Path)
    files_dropped_on_dir = Signal(list, Path, object)  # sources, target_dir, Qt.KeyboardModifiers
    reordered = Signal(list)
    item_activated_path = Signal(Path)
    item_activated_command = Signal(object)  # BookmarkItem
    edit_requested = Signal(object)  # BookmarkItem
    remove_requested = Signal(str)

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self.setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemClicked.connect(self._on_click)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)
        self._spring_enabled_fn = lambda: True
        self._spring_delay_fn = lambda: 650
        self._spring_hover = _SpringHoverController(
            self,
            lambda: self._spring_delay_fn(),
            self._on_spring_hover_item,
        )

    def set_spring_hover_config(self, enabled_fn, delay_fn) -> None:
        self._spring_enabled_fn = enabled_fn
        self._spring_delay_fn = delay_fn

    def _on_spring_hover_item(self, _key: object, target_dir: object) -> None:
        if not is_qt_valid(self) or not self._spring_enabled_fn():
            return
        if isinstance(target_dir, Path) and target_dir.is_dir():
            self.item_activated_path.emit(target_dir)

    def _activate_item(self, item: QListWidgetItem) -> None:
        bm: Optional[BookmarkItem] = item.data(ROLE_BOOKMARK_ITEM)
        if bm is not None and bm.item_type == "command":
            self.item_activated_command.emit(bm)
            return
        raw = item.data(Qt.ItemDataRole.UserRole)
        if raw:
            self.item_activated_path.emit(Path(raw))

    def _on_click(self, item: QListWidgetItem) -> None:
        self._activate_item(item)

    def _on_menu(self, pos) -> None:
        item = self.itemAt(pos)
        if not item:
            return
        raw = item.data(Qt.ItemDataRole.UserRole)
        bm: Optional[BookmarkItem] = item.data(ROLE_BOOKMARK_ITEM)
        menu = QMenu(self)
        label = "Run Command" if (bm is not None and bm.item_type == "command") else "Open"
        act_open = menu.addAction(label)
        act_open.triggered.connect(lambda: self._activate_item(item))
        if self._kind == "custom" and bm is not None:
            act_edit = menu.addAction("Edit Shortcut...")
            act_edit.triggered.connect(lambda: self.edit_requested.emit(bm))
        act_rm = menu.addAction("Remove")
        act_rm.triggered.connect(lambda: self.remove_requested.emit(raw))
        menu.exec(self.mapToGlobal(pos))

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            target_item = self.itemAt(pos)
            sources = extract_local_paths_from_mime(event.mimeData())
            armed = False
            if self._spring_enabled_fn() and target_item is not None and sources:
                bm: Optional[BookmarkItem] = target_item.data(ROLE_BOOKMARK_ITEM)
                if bm is not None and bm.item_type == "path":
                    target_dir = Path(bm.path)
                    if can_spring_hover_directory(sources, target_dir):
                        self._spring_hover.arm(str(target_dir), target_dir)
                        armed = True
            if not armed:
                self._spring_hover.cancel()
            event.acceptProposedAction()
        else:
            self._spring_hover.cancel()
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._spring_hover.cancel()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._spring_hover.cancel()
        if event.mimeData().hasUrls():
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            target_item = self.itemAt(pos)
            paths = extract_local_paths_from_mime(event.mimeData())
            if target_item is not None and paths:
                bm: Optional[BookmarkItem] = target_item.data(ROLE_BOOKMARK_ITEM)
                if bm is not None and bm.item_type == "path":
                    target_dir = Path(bm.path)
                    if target_dir.is_dir():
                        self.files_dropped_on_dir.emit(paths, target_dir, QApplication.keyboardModifiers())
                        event.acceptProposedAction()
                        return
            for p in paths:
                if p.is_dir() or (self._kind == "custom" and p.exists()):
                    self.folder_dropped.emit(p)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)
            paths = [self.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.count())]
            self.reordered.emit(paths)

    def sync_height(self) -> None:
        h = max(24, self.count() * 26 + 4) if self.count() else 24
        self.setFixedHeight(h)


class _SectionReorderFilter(QObject):
    """While the layout editor is open, section headers become drag handles."""

    def __init__(self, sidebar: "NavigationSidebar") -> None:
        super().__init__(sidebar)
        self._sidebar = sidebar
        self._press: Optional[tuple[QPushButton, object]] = None

    def eventFilter(self, watched, event) -> bool:
        from PySide6.QtCore import QEvent as _QE

        etype = event.type()
        if etype == _QE.Type.MouseButtonPress:
            self._press = (watched, event.position().toPoint())
        elif etype == _QE.Type.MouseMove and self._press and watched is self._press[0]:
            if (event.position().toPoint() - self._press[1]).manhattanLength() > 8:
                self._press = None
                section = watched.property("section_id")
                if section:
                    from PySide6.QtCore import QMimeData
                    from PySide6.QtGui import QDrag

                    drag = QDrag(watched)
                    mime = QMimeData()
                    mime.setData("application/x-nookfm-sidebar-section", str(section).encode())
                    drag.setMimeData(mime)
                    drag.exec()
                    return True
        elif etype in (_QE.Type.DragEnter, _QE.Type.DragMove):
            if event.mimeData().hasFormat("application/x-nookfm-sidebar-section"):
                event.acceptProposedAction()
                return True
        elif etype == _QE.Type.Drop and event.mimeData().hasFormat("application/x-nookfm-sidebar-section"):
            source = bytes(event.mimeData().data("application/x-nookfm-sidebar-section")).decode()
            target = str(watched.property("section_id") or "")
            if source and target and source != target:
                self._sidebar.move_section_before(source, target)
            event.acceptProposedAction()
            return True
        elif etype == _QE.Type.MouseButtonRelease:
            self._press = None
        return False


class NavigationSidebar(QFrame):
    """Left sidebar with Places, Library, Bookmarks, Devices, Network, and Custom Shortcuts."""

    navigate_requested = Signal(Path)
    command_requested = Signal(object)  # BookmarkItem
    open_special_requested = Signal(str)  # "recent", "trash"
    status_message = Signal(str, str)
    files_dropped_on_dir = Signal(list, Path, str)
    files_dropped_on_trash = Signal(list)
    _bookmarks_sig = Signal()
    _config_sig = Signal(str)

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self.setObjectName("SidebarPanel")
        self._original_icons: dict[int, object] = {}
        self._layout_editing = False
        self._reorder_filter = _SectionReorderFilter(self)
        self._core = core
        self._unsubs: list = []
        self._rebuild_queued = False
        self.setMinimumWidth(160)
        self._spring_hover = _SpringHoverController(
            self,
            lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
            self._on_spring_hover_dir,
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self._scroll, 1)

        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(6, 6, 6, 8)
        self._layout.setSpacing(6)
        self._scroll.setWidget(self._container)

        self._sections: dict[str, _CollapsibleSection] = {}
        self.rebuild()

        self._bookmarks_sig.connect(self._refresh_bookmarks)
        self._config_sig.connect(self._handle_config_key)
        self._unsubs.append(core.events.subscribe("bookmarks.changed", lambda *_: safe_emit(self, self._bookmarks_sig)))
        self._unsubs.append(core.events.subscribe("config.changed", self._on_config_event))
        self.destroyed.connect(self.cleanup)

    def cleanup(self) -> None:
        mark_destroyed(self)
        if is_qt_valid(self._spring_hover):
            self._spring_hover.cleanup()
        for unsub in list(self._unsubs):
            try:
                unsub()
            except Exception:
                pass
        self._unsubs.clear()

    def _on_spring_hover_dir(self, _key: object, target_dir: object) -> None:
        if not is_qt_valid(self):
            return
        if not bool(self._core.config.get("files.spring_loaded_enabled", True)):
            return
        if isinstance(target_dir, Path) and target_dir.is_dir():
            self.navigate_requested.emit(target_dir)

    def _on_config_event(self, _ev, payload) -> None:
        if isinstance(payload, dict):
            key = str(payload.get("key", ""))
            if key in ("sidebars.visible_sections", "sidebars.icons_only", "sidebars.rail_width", "sidebars.rail_icon_size", "sidebars.downloader"):
                safe_emit(self, self._config_sig, key)

    def _handle_config_key(self, key: str) -> None:
        if key in ("sidebars.visible_sections", "sidebars.icons_only", "sidebars.rail_width", "sidebars.rail_icon_size", "sidebars.downloader") and not self._rebuild_queued and is_qt_valid(self):
            self._rebuild_queued = True
            QTimer.singleShot(0, self._deferred_rebuild)

    def _deferred_rebuild(self) -> None:
        self._rebuild_queued = False
        if is_qt_valid(self):
            self.rebuild()

    def set_layout_editing(self, active: bool) -> None:
        """While the layout editor is open, section headers become drag handles."""
        self._layout_editing = active
        self._apply_edit_filters()

    def _apply_edit_filters(self) -> None:
        for section in self._sections.values():
            header = section.header_btn
            if self._layout_editing:
                header.setAcceptDrops(True)
                header.installEventFilter(self._reorder_filter)
            else:
                header.removeEventFilter(self._reorder_filter)
                header.setAcceptDrops(False)

    def move_section_before(self, source: str, target: str) -> None:
        """Persist the dragged order; rebuilding paints it."""
        order = list(self._sections.keys())
        if source not in order or target not in order or source == target:
            return
        order.remove(source)
        order.insert(order.index(target), source)
        self._core.config.set("sidebars.section_order", order)
        self.rebuild()

    def apply_look(self, config) -> None:
        """Take the sidebar's look from the look registry, and match the theme's light or dark palette."""
        from nookfm.design.parts import (
            ATLAS_COLORS,
            ATLAS_COLORS_DARK,
            atlas_qss_for,
            part_style,
            set_style_if_changed,
            theme_is_dark,
            tint_icon,
        )

        compact = str(config.get("sidebars.density", "comfortable")) == "compact"
        if part_style(config, "sidebar") == "atlas":
            dark = theme_is_dark(config)
            colors = ATLAS_COLORS_DARK if dark else ATLAS_COLORS
            pad = "3px 8px" if compact else "6px 10px"
            self.setObjectName("Sidebar")
            self.setAttribute(Qt.WA_StyledBackground, True)
            self.setMinimumWidth(200)
            from nookfm.design.presets import sidebar_overlay_qss

            set_style_if_changed(self, atlas_qss_for(config, "sidebar") + sidebar_overlay_qss(config))
            self._style_sidebar_buttons(pad, colors["text"], tint_icon)
        else:
            from nookfm.design.presets import sidebar_overlay_qss

            pad = "2px 8px" if compact else "4px 8px"
            self.setObjectName("SidebarPanel")
            set_style_if_changed(self, sidebar_overlay_qss(config))
            self.setMinimumWidth(160)
            self._style_sidebar_buttons(pad, None, tint_icon)
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        if self.icons_only():
            self._apply_icons_only()
        else:
            self.setMaximumWidth(16777215)
            self._layout.setContentsMargins(6, 6, 6, 8)
            self._layout.setSpacing(6)

    def icons_only(self) -> bool:
        return bool(self._core.config.get("sidebars.icons_only", False))

    def _apply_icons_only(self) -> None:
        """Compact Rail: a narrow strip of icons. Names move to tooltips; sections get thin dividers."""
        if not self.icons_only():
            return
        rw = rail_width(self._core.config)
        ic = rail_icon_size(self._core.config)
        self.setMinimumWidth(rw)
        self.setMaximumWidth(rw)
        self._layout.setContentsMargins(3, 4, 3, 6)
        self._layout.setSpacing(2)
        first = True
        for section in self._sections.values():
            section.header_btn.hide()
            section.divider.setVisible(not first)
            section.body_layout.setContentsMargins(0, 1, 0, 1)
            section.body_layout.setSpacing(1)
            first = False
        for button in self.findChildren(QPushButton):
            if not is_qt_valid(button) or button.property("section_id") is not None:
                continue
            text = button.text()
            if button.property("rail_text") is None and text:
                button.setProperty("rail_text", text)
                tip = button.toolTip()
                button.setToolTip(text if not tip or tip == text else f"{text}\n{tip}")
            name = str(button.property("rail_text") or "")
            if button.icon().isNull() and name:
                button.setText(name[:1].upper())
            else:
                button.setText("")
            button.setFixedWidth(rw - 6)
            button.setMinimumHeight(ic + 12)
            button.setIconSize(QSize(ic, ic))
            button.setStyleSheet("text-align: center; padding: 4px 0px;")
        for lst in self.findChildren(BookmarkDropList):
            for i in range(lst.count()):
                item = lst.item(i)
                if item.data(RAIL_ROLE) is None:
                    item.setData(RAIL_ROLE, item.text())
                name = str(item.data(RAIL_ROLE) or "")
                item.setToolTip(name)
                item.setText("" if not item.icon().isNull() else name[:1].upper())
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            lst.setIconSize(QSize(ic, ic))
        for label in self.findChildren(QLabel):
            if is_qt_valid(label) and label.objectName() == "MutedLabel":
                label.hide()

    def mark_current(self, path: Optional[Path], special: str = "") -> None:
        """Mark the place button that matches the folder in view (setting: sidebars.highlight_current)."""
        self._current_place = (path, special)
        wanted = ""
        if path is not None and not special and bool(self._core.config.get("sidebars.highlight_current", True)):
            wanted = str(path)
        best = None
        best_len = -1
        for button in self.findChildren(QPushButton):
            if not is_qt_valid(button):
                continue
            target = button.property("nav_target")
            if wanted and target and (wanted == target):
                best, best_len = button, len(str(target))
        for button in self.findChildren(QPushButton):
            if not is_qt_valid(button):
                continue
            on = "true" if (button is best) else "false"
            if button.property("nav_target") is not None and button.property("current") != on:
                button.setProperty("current", on)
                style = button.style()
                style.unpolish(button)
                style.polish(button)

    def _style_sidebar_buttons(self, pad: str, icon_color: Optional[str], tint_icon) -> None:
        """Row padding follows the density setting; pack icons take one color per look."""
        from PySide6.QtWidgets import QPushButton, QToolButton

        for button in self.findChildren(QPushButton) + self.findChildren(QToolButton):
            if not is_qt_valid(button):
                continue
            if button.objectName() == "GhostButton":
                sheet = f"text-align: left; padding: {pad};"
                if button.styleSheet() != sheet:
                    button.setStyleSheet(sheet)
            icon = button.icon()
            if icon is None or icon.isNull():
                continue
            key = id(button)
            if key not in self._original_icons:
                self._original_icons[key] = icon
            original = self._original_icons[key]
            size = button.iconSize().width() or 18
            button.setIcon(tint_icon(original, icon_color, size) if icon_color else original)

    def rebuild(self) -> None:
        if not is_qt_valid(self):
            return
        clear_focus_safely(self)
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._sections.clear()
        quick = getattr(self, "_quick_dl", None)
        if quick is not None:
            quick.setParent(None)  # survives the rebuild so a running download is not lost

        visible = set(self._core.config.get("sidebars.visible_sections", ["places", "library", "favorites", "bookmarks", "tags", "devices", "custom"]) or [])
        collapsed = set(self._core.config.get("sidebars.collapsed_sections", []) or [])

        if "places" in visible:
            sec = self._make_section("places", "Places", "places" in collapsed)
            ud = self._core.user_dirs
            places = [
                ("Home", ud.get("HOME", Path.home()), ("folder-home", "user-home")),
                ("Desktop", ud.get("DESKTOP", Path.home() / "Desktop"), ("folder-desktop", "user-desktop")),
                ("Documents", ud.get("DOCUMENTS", Path.home() / "Documents"), ("folder-documents", "user-documents")),
                ("Downloads", ud.get("DOWNLOAD", Path.home() / "Downloads"), ("folder-downloads", "folder-download", "user-downloads")),
                ("Pictures", ud.get("PICTURES", Path.home() / "Pictures"), ("folder-images", "user-pictures")),
                ("Music", ud.get("MUSIC", Path.home() / "Music"), ("folder-music", "user-music")),
                ("Videos", ud.get("VIDEOS", Path.home() / "Videos"), ("folder-videos", "user-videos")),
            ]
            for label, path, icon_names in places:
                if path.exists():
                    sec.body_layout.addWidget(
                        self._nav_btn(
                            label,
                            f"{path} (drop files here to move/copy)",
                            lambda _=False, p=path: self.navigate_requested.emit(p),
                            icon_names=icon_names,
                            drop_dir=path,
                        )
                    )

        if "library" in visible:
            sec = self._make_section("library", "Library", "library" in collapsed)
            if bool(self._core.config.get("design.home_page", False)):
                sec.body_layout.addWidget(self._nav_btn("Start Page", "Pinned and recently visited folders", lambda: self.open_special_requested.emit("home"), icon_names=("go-home", "user-home", "folder-home")))
            sec.body_layout.addWidget(self._nav_btn("Recent Files", "Recently opened files", lambda: self.open_special_requested.emit("recent"), icon_names=("document-open-recent", "folder-recent")))
            trash_btn = self._nav_btn("Trash", "Trash bin (drop files here to move to Trash)", lambda: self.open_special_requested.emit("trash"), icon_names=("user-trash", "user-trash-full"))
            trash_btn.dropped_paths.connect(lambda srcs, _m: self.files_dropped_on_trash.emit(srcs))
            sec.body_layout.addWidget(trash_btn)

        if "favorites" in visible:
            sec = self._make_section("favorites", "Starred", "favorites" in collapsed)
            self._fav_list = BookmarkDropList("favorite")
            self._fav_list.set_spring_hover_config(
                lambda: bool(self._core.config.get("files.spring_loaded_enabled", True)),
                lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
            )
            self._fav_list.item_activated_path.connect(self.navigate_requested.emit)
            self._fav_list.folder_dropped.connect(lambda p: self._core.bookmarks.add(p, kind="favorite"))
            self._fav_list.files_dropped_on_dir.connect(lambda srcs, dst, mods: self._emit_dir_drop(srcs, mods, dst))
            self._fav_list.remove_requested.connect(lambda p: self._core.bookmarks.remove(p, kind="favorite"))
            self._fav_list.reordered.connect(lambda ps: self._core.bookmarks.reorder("favorite", ps))
            sec.body_layout.addWidget(self._fav_list)
        else:
            self._fav_list = None

        if "bookmarks" in visible:
            sec = self._make_section("bookmarks", "Bookmarks", "bookmarks" in collapsed)
            self._bm_list = BookmarkDropList("bookmark")
            self._bm_list.set_spring_hover_config(
                lambda: bool(self._core.config.get("files.spring_loaded_enabled", True)),
                lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
            )
            self._bm_list.item_activated_path.connect(self.navigate_requested.emit)
            self._bm_list.folder_dropped.connect(lambda p: self._core.bookmarks.add(p, kind="bookmark"))
            self._bm_list.files_dropped_on_dir.connect(lambda srcs, dst, mods: self._emit_dir_drop(srcs, mods, dst))
            self._bm_list.remove_requested.connect(lambda p: self._core.bookmarks.remove(p, kind="bookmark"))
            self._bm_list.reordered.connect(lambda ps: self._core.bookmarks.reorder("bookmark", ps))
            sec.body_layout.addWidget(self._bm_list)
            add_bm = QPushButton("+ Add Bookmark")
            add_bm.setObjectName("GhostButton")
            add_bm.clicked.connect(self._prompt_add_bookmark)
            sec.body_layout.addWidget(add_bm)
        else:
            self._bm_list = None

        if "devices" in visible:
            sec = self._make_section("devices", "Drives & Network", "devices" in collapsed)
            self._devices_box = QVBoxLayout()
            self._devices_box.setContentsMargins(0, 0, 0, 0)
            self._devices_box.setSpacing(2)
            sec.body_layout.addLayout(self._devices_box)
            self.refresh_devices()

        if "custom" in visible:
            sec = self._make_section("custom", "Custom Shortcuts", "custom" in collapsed)
            self._custom_list = BookmarkDropList("custom")
            self._custom_list.set_spring_hover_config(
                lambda: bool(self._core.config.get("files.spring_loaded_enabled", True)),
                lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
            )
            self._custom_list.item_activated_path.connect(self.navigate_requested.emit)
            self._custom_list.item_activated_command.connect(self.command_requested.emit)
            self._custom_list.folder_dropped.connect(lambda p: self._core.bookmarks.add(p, kind="custom"))
            self._custom_list.files_dropped_on_dir.connect(lambda srcs, dst, mods: self._emit_dir_drop(srcs, mods, dst))
            self._custom_list.remove_requested.connect(lambda p: self._core.bookmarks.remove(p, kind="custom"))
            self._custom_list.edit_requested.connect(self._prompt_edit_custom_shortcut)
            self._custom_list.reordered.connect(lambda ps: self._core.bookmarks.reorder("custom", ps))
            sec.body_layout.addWidget(self._custom_list)
            add_custom = QPushButton("+ Add Shortcut / Command")
            add_custom.setObjectName("GhostButton")
            add_custom.clicked.connect(self._prompt_add_custom_shortcut)
            sec.body_layout.addWidget(add_custom)
        else:
            self._custom_list = None

        if "tags" in visible and bool(self._core.config.get("files.tags_enabled", True)):
            from nookfm.filesystem import tags as tags_mod

            sec = self._make_section("tags", "Tags", "tags" in collapsed)
            sec.body_layout.addWidget(
                self._nav_btn(
                    "Starred",
                    "Every starred file and folder",
                    lambda: self.open_special_requested.emit("starred"),
                    icon_names=("starred", "emblem-favorite", "non-starred"),
                )
            )
            counts = tags_mod.all_tags(self._core.config)
            for tag, count in counts.items():
                sec.body_layout.addWidget(
                    self._nav_btn(
                        f"{tag}  ({count})",
                        f"Everything tagged '{tag}'",
                        lambda _=False, t=tag: self.open_special_requested.emit(f"tag:{t}"),
                        icon_names=("tag", "tag-symbolic", "folder-tag"),
                    )
                )
            if not counts:
                hint = QLabel("Right-click a file and use Tags to add one")
                hint.setObjectName("MutedLabel")
                hint.setWordWrap(True)
                sec.body_layout.addWidget(hint)

        if bool(self._core.config.get("sidebars.downloader", True)):
            from nookfm.ui.quick_download import QuickDownload

            sec = self._make_section("downloader", "Downloader", "downloader" in collapsed)
            if getattr(self, "_quick_dl", None) is None:
                self._quick_dl = QuickDownload(self._core.config)
            sec.body_layout.addWidget(self._quick_dl)
            self._quick_dl.show()

        # Plugin sidebar pages
        for spec in self._core.plugins.sidebar_pages():
            sec = self._make_section(f"plugin_{spec.page_id}", spec.title, False)
            try:
                sec.body_layout.addWidget(spec.widget_factory(self))
            except Exception:
                pass
        self._remark_current()

        self._apply_section_order()
        self.apply_look(self._core.config)
        if self._layout_editing:
            self._apply_edit_filters()
        self._layout.addStretch(1)
        self._refresh_bookmarks()

    def _remark_current(self) -> None:
        place = getattr(self, "_current_place", None)
        if place is not None:
            self.mark_current(place[0], place[1])

    def _section_title(self, sec_id: str, default: str) -> str:
        titles = self._core.config.get("sidebars.section_titles", {}) or {}
        if isinstance(titles, dict):
            custom = str(titles.get(sec_id, "") or "").strip()
            if custom:
                return custom
        return default

    def _apply_section_order(self) -> None:
        """Reorder the section widgets to the configured order."""
        order = self._core.config.get("sidebars.section_order", []) or []
        if not isinstance(order, list) or not order:
            return
        present = [sid for sid in order if sid in self._sections]
        for sid in self._sections:
            if sid not in present:
                present.append(sid)
        for index, sid in enumerate(present):
            widget = self._sections[sid]
            self._layout.removeWidget(widget)
            self._layout.insertWidget(index, widget)
        self._sections = {sid: self._sections[sid] for sid in present}

    def _make_section(self, sec_id: str, title: str, collapsed: bool) -> _CollapsibleSection:
        sec = _CollapsibleSection(sec_id, self._section_title(sec_id, title), collapsed)
        sec.toggled.connect(self._on_section_toggled)
        self._sections[sec_id] = sec
        self._layout.addWidget(sec)
        return sec

    def _on_section_toggled(self, sec_id: str, collapsed: bool) -> None:
        cur = set(self._core.config.get("sidebars.collapsed_sections", []) or [])
        if collapsed:
            cur.add(sec_id)
        else:
            cur.discard(sec_id)
        self._core.config.set("sidebars.collapsed_sections", sorted(cur))

    def _nav_btn(
        self,
        text: str,
        tip: str,
        slot,
        drop_dir: Optional[Path] = None,
        icon_names: tuple[str, ...] = (),
    ) -> _SidebarDropButton:
        btn = _SidebarDropButton(text)
        if not bool(self._core.config.get("sidebars.show_icons", True)):
            icon_names = ()
        if icon_names:
            icon = named_icon(icon_names[0], size=18, fallbacks=icon_names[1:])
            if icon is None:
                from nookfm.ui.icons import ACTION_ICONS, action_icon

                for key, names in ACTION_ICONS.items():
                    if icon_names[0] in names:
                        icon = action_icon(key, 18)
                        break
            if icon is not None:
                btn.setIcon(icon)
                btn.setIconSize(QSize(18, 18))
        btn.setObjectName("GhostButton")
        btn.setToolTip(tip)
        pad = "2px 8px" if str(self._core.config.get("sidebars.density", "comfortable")) == "compact" else "4px 8px"
        btn.setStyleSheet(f"text-align: left; padding: {pad};")
        btn.clicked.connect(slot)
        if drop_dir is not None:
            btn.setProperty("nav_target", str(drop_dir))
            btn.dropped_paths.connect(lambda srcs, mods, dst=drop_dir: self._emit_dir_drop(srcs, mods, dst))
            btn.drag_hovered.connect(
                lambda dst=drop_dir: self._spring_hover.arm(str(dst), dst)
                if bool(self._core.config.get("files.spring_loaded_enabled", True))
                else self._spring_hover.cancel()
            )
            btn.drag_left.connect(self._spring_hover.cancel)
        return btn

    def _emit_dir_drop(self, sources: list[Path], mods: Qt.KeyboardModifiers, target: Path) -> None:
        op = resolve_drop_operation(
            bool(mods & Qt.KeyboardModifier.ControlModifier),
            bool(mods & Qt.KeyboardModifier.ShiftModifier),
            bool(mods & Qt.KeyboardModifier.AltModifier),
            sources,
            target,
        )
        if can_drop_onto_directory(sources, target, op):
            self.files_dropped_on_dir.emit(sources, target, op)

    def _refresh_bookmarks(self) -> None:
        for widget, kind, prefix in (
            (getattr(self, "_fav_list", None), "favorite", ""),
            (getattr(self, "_bm_list", None), "bookmark", ""),
            (getattr(self, "_custom_list", None), "custom", ""),
        ):
            if widget is None:
                continue
            widget.clear()
            for bm in self._core.bookmarks.list_by_kind(kind):
                icon_prefix = "⌘  " if bm.item_type == "command" else prefix
                item = QListWidgetItem(f"{icon_prefix}{bm.name}")
                item.setData(Qt.ItemDataRole.UserRole, bm.path)
                item.setData(ROLE_BOOKMARK_ITEM, bm)
                tip = f"Command: {bm.command}" if bm.item_type == "command" else bm.path
                item.setToolTip(tip)
                widget.addItem(item)
            widget.sync_height()
        self._apply_icons_only()

    def refresh_devices(self) -> None:
        box = getattr(self, "_devices_box", None)
        if box is None:
            return
        while box.count():
            it = box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif it.layout() is not None:
                sub_lay = it.layout()
                while sub_lay.count():
                    sub = sub_lay.takeAt(0)
                    if sub.widget():
                        sub.widget().deleteLater()
                sub_lay.deleteLater()

        for dev in self._core.mounts.list_mounts():
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            tag = "NET" if dev.is_network else ("USB" if dev.is_removable else "")
            free_info = f" ({format_size(dev.free_bytes)} free)" if dev.total_bytes > 0 else ""
            if str(dev.mount_point or "") == "/":
                label = "Filesystem"
            elif tag:
                label = f"[{tag}] {dev.name}"
            else:
                label = dev.name
            btn = self._nav_btn(
                label,
                f"{dev.device} · {dev.fs_type}{free_info}\nMounted: {'Yes' if dev.is_mounted else 'No'}",
                lambda _=False, d=dev: self._activate_device(d),
                drop_dir=dev.mount_point if dev.is_mounted else None,
                icon_names=("network-workgroup", "folder-remote") if dev.is_network else (
                    ("drive-removable-media-usb", "drive-removable-media", "drive-harddisk") if dev.is_removable
                    else ("drive-harddisk", "drive-harddisk-system", "computer", "folder")
                ),
            )
            row.addWidget(btn, 1)
            if dev.is_removable and dev.is_mounted:
                eject = QPushButton("⏏")
                eject.setObjectName("GhostButton")
                eject.setFixedWidth(26)
                eject.setToolTip(f"Safely unmount {dev.name}")
                eject.clicked.connect(lambda _=False, d=dev: self._unmount_device(d))
                row.addWidget(eject)
            box.addWidget(row_widget)
        self._apply_icons_only()

    def _activate_device(self, dev: MountDevice) -> None:
        if dev.is_mounted and dev.mount_point is not None:
            self.navigate_requested.emit(dev.mount_point)
        else:
            ok, msg = self._core.mounts.mount_device(dev)
            self.status_message.emit(msg, "info" if ok else "error")
            self.refresh_devices()

    def _unmount_device(self, dev: MountDevice) -> None:
        ok, msg = self._core.mounts.unmount_device(dev)
        self.status_message.emit(msg, "success" if ok else "error")
        self.refresh_devices()

    def _prompt_add_bookmark(self, kind: str = "bookmark") -> None:
        path_str, ok = QInputDialog.getText(self, "Add Location", "Folder path:", text=str(Path.home()))
        if ok and path_str.strip():
            p = Path(path_str.strip()).expanduser()
            if p.is_dir():
                self._core.bookmarks.add(p, kind=kind)
            else:
                self.status_message.emit(f"Directory not found: {p}", "error")

    def _prompt_add_custom_shortcut(self) -> None:
        dlg = _AddShortcutDialog(parent=self)
        if not dlg.exec():
            return
        mode = dlg.type_combo.currentData()
        name = dlg.name_edit.text().strip()
        target = dlg.target_edit.text().strip()
        if not target:
            return
        if mode == "command":
            self._core.bookmarks.add_command(
                name=name or target.split()[0],
                command=target,
                working_dir=dlg.cwd_edit.text().strip(),
                run_in_terminal=dlg.term_cb.isChecked(),
                kind="custom",
            )
        else:
            p = Path(target).expanduser()
            if p.exists():
                self._core.bookmarks.add(p, name=name or p.name or str(p), kind="custom")
            else:
                self.status_message.emit(f"Path not found: {p}", "error")

    def _prompt_edit_custom_shortcut(self, bm: BookmarkItem) -> None:
        dlg = _AddShortcutDialog(existing=bm, parent=self)
        if not dlg.exec():
            return
        mode = dlg.type_combo.currentData()
        name = dlg.name_edit.text().strip()
        target = dlg.target_edit.text().strip()
        if not target:
            return
        if mode == "command":
            self._core.bookmarks.update_item(
                bm.path,
                kind="custom",
                item_type="command",
                name=name or target.split()[0],
                command=target,
                working_dir=dlg.cwd_edit.text().strip(),
                run_in_terminal=dlg.term_cb.isChecked(),
            )
        else:
            p = Path(target).expanduser()
            if p.exists():
                self._core.bookmarks.update_item(
                    bm.path,
                    kind="custom",
                    item_type="path",
                    name=name or p.name or str(p),
                    new_path=str(p),
                    command="",
                    working_dir="",
                    run_in_terminal=False,
                )
            else:
                self.status_message.emit(f"Path not found: {p}", "error")
