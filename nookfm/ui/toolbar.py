"""Top navigation toolbar with clickable breadcrumbs, editable path bar, view switcher, and quick tools."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, QStringListModel, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QWidget,
)

from nookfm.ui.dnd import (
    can_drop_onto_directory,
    create_spring_hover_controller_qt,
    extract_local_paths_from_mime,
    resolve_drop_operation,
)
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid
from nookfm.ui.glyphs import glyph
from nookfm.ui.icons import action_icon

_SpringHoverController = create_spring_hover_controller_qt()


class _DropButton(QPushButton):
    """PushButton that accepts local file URL drops and optional spring-hover feedback."""

    dropped_urls = Signal(list, object)  # list[Path], Qt.KeyboardModifiers
    drag_hovered = Signal()
    drag_left = Signal()

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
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
            self.dropped_urls.emit(paths, QApplication.keyboardModifiers())
            event.acceptProposedAction()


def _path_completions(raw: str, limit: int = 200) -> list[str]:
    """Directories and files that continue the path fragment being typed."""
    import os

    text = os.path.expanduser((raw or "").strip())
    if not text:
        return []
    if text.endswith(os.sep):
        base, prefix, head = text, "", text
    else:
        idx = text.rfind(os.sep)
        if idx == -1:
            base, prefix, head = ".", text, ""
        else:
            base = text[:idx] or os.sep
            prefix = text[idx + 1:]
            head = base if base.endswith(os.sep) else base + os.sep
    try:
        with os.scandir(base) as it:
            names = [e.name for e in it if e.name.lower().startswith(prefix.lower())]
    except OSError:
        return []
    names.sort(key=str.lower)
    out: list[str] = []
    for name in names[:limit]:
        candidate = head + name
        try:
            if os.path.isdir(os.path.join(base, name)):
                candidate += os.sep
        except OSError:
            pass
        out.append(candidate)
    return out


class BreadcrumbBar(QWidget):
    """Clickable and droppable breadcrumb segments for current path with spring-loaded drag hover."""

    path_clicked = Signal(Path)
    edit_requested = Signal()
    files_dropped = Signal(list, Path, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(4, 2, 4, 2)
        self._layout.setSpacing(2)
        self._current_path = Path.home()
        self._spring_enabled_fn = lambda: True
        self._spring_delay_fn = lambda: 650
        self._spring_hover = _SpringHoverController(
            self,
            lambda: self._spring_delay_fn(),
            self._on_spring_hover_segment,
        )

    def set_spring_hover_config(self, enabled_fn, delay_fn) -> None:
        self._spring_enabled_fn = enabled_fn
        self._spring_delay_fn = delay_fn

    def _on_spring_hover_segment(self, _key: object, target: object) -> None:
        if not is_qt_valid(self) or not self._spring_enabled_fn():
            return
        if isinstance(target, Path) and target.is_dir() and target != self._current_path:
            self.path_clicked.emit(target)

    def set_path(self, path: Path) -> None:
        self._current_path = path
        self._spring_hover.cancel()
        clear_focus_safely(self)
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        parts = path.parts
        accum = Path("/")
        for idx, part in enumerate(parts):
            if idx == 0:
                accum = Path(part)
                label = "/"
            else:
                accum = accum / part
                label = part
            target = accum
            btn = _DropButton(label)
            btn.setObjectName("GhostButton")
            btn.setFlat(True)
            btn.setToolTip(f"{target} (click to open, hover while dragging to travel, drop files to move/copy)")
            btn.clicked.connect(lambda _=False, p=target: self.path_clicked.emit(p))
            btn.dropped_urls.connect(lambda srcs, mods, dst=target: self._handle_drop(srcs, mods, dst))
            if target != path:
                btn.drag_hovered.connect(
                    lambda dst=target: self._spring_hover.arm(str(dst), dst)
                    if self._spring_enabled_fn()
                    else self._spring_hover.cancel()
                )
            else:
                btn.drag_hovered.connect(self._spring_hover.cancel)
            btn.drag_left.connect(self._spring_hover.cancel)
            self._layout.addWidget(btn)
            if idx < len(parts) - 1:
                sep = QLabel("›")
                sep.setObjectName("MutedLabel")
                self._layout.addWidget(sep)

        self._layout.addStretch(1)

    def _handle_drop(self, sources: list[Path], mods: Qt.KeyboardModifiers, target: Path) -> None:
        self._spring_hover.cancel()
        op = resolve_drop_operation(
            bool(mods & Qt.KeyboardModifier.ControlModifier),
            bool(mods & Qt.KeyboardModifier.ShiftModifier),
            bool(mods & Qt.KeyboardModifier.AltModifier),
            sources,
            target,
        )
        if can_drop_onto_directory(sources, target, op):
            self.files_dropped.emit(sources, target, op)

    def mouseDoubleClickEvent(self, event) -> None:
        self.edit_requested.emit()
        super().mouseDoubleClickEvent(event)


class NookToolbar(QFrame):
    """Primary toolbar designed cleanly for 1366x768 displays."""

    back_requested = Signal()
    forward_requested = Signal()
    up_requested = Signal()
    home_requested = Signal()
    refresh_requested = Signal()
    navigate_requested = Signal(Path)
    view_mode_changed = Signal(str)
    split_view_toggled = Signal()
    toggle_hidden_requested = Signal(bool)
    toggle_search_requested = Signal()
    zoxide_requested = Signal()
    url_requested = Signal(str)
    convert_requested = Signal()
    batch_requested = Signal()
    settings_requested = Signal()
    palette_requested = Signal()
    layout_edit_requested = Signal()
    topbar_order_changed = Signal(list)
    toggle_inspector_requested = Signal()
    hotkeys_requested = Signal()
    files_dropped_on_path = Signal(list, Path, str)
    files_dropped_for_convert = Signal(list)
    files_dropped_for_batch = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolbarFrame")
        self._original_icons: dict[int, QIcon] = {}
        self._layout_editing = False
        self._reorder_press = None
        self._show_breadcrumbs = True
        layout = QHBoxLayout(self)
        self._toolbar_layout = layout
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(4)

        self.btn_back = QToolButton()
        self.btn_back.setText("←")
        self.btn_back.setToolTip("Back (Alt+Left)")
        self.btn_back.clicked.connect(self.back_requested.emit)

        self.btn_forward = QToolButton()
        self.btn_forward.setText("→")
        self.btn_forward.setToolTip("Forward (Alt+Right)")
        self.btn_forward.clicked.connect(self.forward_requested.emit)

        self.btn_up = QToolButton()
        self.btn_up.setText("↑")
        self.btn_up.setToolTip("Parent Folder (Alt+Up)")
        self.btn_up.clicked.connect(self.up_requested.emit)

        self.btn_home = QToolButton()
        self.btn_home.setText("⌂")
        self.btn_home.setToolTip("Home")
        self.btn_home.clicked.connect(self.home_requested.emit)

        self.btn_refresh = QToolButton()
        self.btn_refresh.setText("↻")
        self.btn_refresh.setToolTip("Refresh (Ctrl+R / F5)")
        self.btn_refresh.clicked.connect(self.refresh_requested.emit)

        for b in (self.btn_back, self.btn_forward, self.btn_up, self.btn_home, self.btn_refresh):
            layout.addWidget(b)

        # Breadcrumb / editable location bar stack
        self._loc_stack = QStackedWidget()
        self.breadcrumbs = BreadcrumbBar()
        self.breadcrumbs.path_clicked.connect(self.navigate_requested.emit)
        self.breadcrumbs.edit_requested.connect(self.focus_location_edit)
        self.breadcrumbs.files_dropped.connect(self.files_dropped_on_path.emit)

        self.location_edit = QLineEdit()
        self.location_edit.setPlaceholderText("Enter path or z:<query>...")
        self.location_edit.returnPressed.connect(self._on_location_entered)
        self._loc_completer_model = QStringListModel(self)
        self._loc_completer = QCompleter(self._loc_completer_model, self)
        self._loc_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._loc_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._loc_completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        # Fill the model before the line edit asks the completer to pop up.
        self.location_edit.textEdited.connect(self._update_location_completions)
        self.location_edit.setCompleter(self._loc_completer)

        self._loc_stack.addWidget(self.breadcrumbs)
        self._loc_stack.addWidget(self.location_edit)
        layout.addWidget(self._loc_stack, 1)

        self.btn_edit_loc = QToolButton()
        self.btn_edit_loc.setText(glyph("edit", "Edit"))
        self.btn_edit_loc.setToolTip("Edit Location (Ctrl+L)")
        self.btn_edit_loc.clicked.connect(self.toggle_location_edit)
        layout.addWidget(self.btn_edit_loc)

        # View mode buttons (compact clear icons)
        self._view_buttons: dict[str, QToolButton] = {}
        # Text style shows words, Nerd Font style shows matching glyphs.
        modes = [
            ("grid", glyph("grid", "Grid"), "Grid View"),
            ("detailed", glyph("list", "List"), "Detailed List"),
            ("compact", glyph("menu", "Compact"), "Compact List"),
            ("gallery", glyph("image", "Gallery"), "Gallery View"),
            ("media", glyph("image", "Media"), "Media View: justified photos and video cards"),
            ("column", glyph("columns", "Columns"), "Column View"),
            ("tree", glyph("tree", "Tree"), "Tree View"),
        ]
        for mode_id, glyph_text, tip in modes:
            btn = QToolButton()
            btn.setText(glyph_text)
            btn.setToolTip(tip)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, m=mode_id: self.view_mode_changed.emit(m))
            self._view_buttons[mode_id] = btn
            if mode_id in ("grid", "detailed", "compact"):
                layout.addWidget(btn)
            else:
                # Gallery / column / tree stay available from the more menu.
                btn.setParent(self)
                btn.hide()

        self.btn_split = QToolButton()
        self.btn_split.setText("◫")
        self.btn_split.setCheckable(True)
        self.btn_split.setChecked(False)
        self.btn_split.setToolTip("Toggle Split View (F3 / Ctrl+\\)")
        self.btn_split.clicked.connect(self.split_view_toggled.emit)

        self.btn_hidden = QToolButton()
        self.btn_hidden.setText(".*")
        self.btn_hidden.setCheckable(True)
        self.btn_hidden.setToolTip("Show Hidden Files (Ctrl+H)")
        self.btn_hidden.toggled.connect(self.toggle_hidden_requested.emit)

        self.btn_zoxide = QToolButton()
        self.btn_zoxide.setText("z")
        self.btn_zoxide.setToolTip("Zoxide Quick Jump (Ctrl+J)")
        self.btn_zoxide.clicked.connect(self.zoxide_requested.emit)

        self.btn_inspector = QToolButton()
        self.btn_inspector.setText("▤")
        self.btn_inspector.setCheckable(True)
        self.btn_inspector.setToolTip("Toggle Side Panel: preview, details, git changes (F9)")
        self.btn_inspector.clicked.connect(self.toggle_inspector_requested.emit)
        layout.addWidget(self.btn_inspector)

        self.btn_search = QToolButton()
        self.btn_search.setText("⌕")
        self.btn_search.setToolTip("s-search (Ctrl+S / Ctrl+F)")
        self.btn_search.clicked.connect(self.toggle_search_requested.emit)
        layout.addWidget(self.btn_search)

        self.btn_convert = _DropButton("ffc")
        self.btn_convert.setObjectName("GhostButton")
        self.btn_convert.setToolTip("Open ffc Conversion Center (Ctrl+Shift+C) — or drop files here to convert")
        self.btn_convert.clicked.connect(self.convert_requested.emit)
        self.btn_convert.dropped_urls.connect(lambda srcs, _mods: self.files_dropped_for_convert.emit(srcs))

        self.btn_batch = _DropButton("Batch")
        self.btn_batch.setObjectName("GhostButton")
        self.btn_batch.setToolTip("Batch Actions: Bulk Rename, Move & Copy (Ctrl+B) — or drop files here")
        self.btn_batch.clicked.connect(self.batch_requested.emit)
        self.btn_batch.dropped_urls.connect(lambda srcs, _mods: self.files_dropped_for_batch.emit(srcs))

        self.btn_layout_edit = QToolButton()
        self.btn_layout_edit.setText(glyph("layout", "Layout"))
        self.btn_layout_edit.setToolTip("Layout editor: resize, hide and restyle the window itself (Ctrl+Shift+E)")
        self.btn_layout_edit.setCheckable(True)
        self.btn_layout_edit.clicked.connect(self.layout_edit_requested.emit)

        self.btn_hotkeys = QToolButton()
        self.btn_hotkeys.setText("⌨")
        self.btn_hotkeys.setToolTip("Keyboard Shortcuts Overlay (?, F1, Ctrl+/)")
        self.btn_hotkeys.clicked.connect(self.hotkeys_requested.emit)

        self.btn_settings = QToolButton()
        self.btn_settings.setText(glyph("settings", "Settings"))
        self.btn_settings.setToolTip("Settings Center (Ctrl+,)")
        self.btn_settings.clicked.connect(self.settings_requested.emit)

        # Daily navigation stays in the bar; everything else lives behind one menu.
        for _btn in (
            self.btn_split,
            self.btn_hidden,
            self.btn_zoxide,
            self.btn_convert,
            self.btn_batch,
            self.btn_layout_edit,
            self.btn_hotkeys,
            self.btn_settings,
        ):
            _btn.setParent(self)
            _btn.hide()

        self.btn_more = QToolButton()
        self.btn_more.setText("⋯")
        self.btn_more.setToolTip("More actions")
        self.btn_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._overflow_menu = QMenu(self.btn_more)
        self._overflow_conns: list[tuple[object, object]] = []
        self._elements_cfg: dict[str, bool] = {}
        self.btn_more.setMenu(self._overflow_menu)
        layout.addWidget(self.btn_more)
        self._rebuild_overflow_menu()

        self._plugin_buttons_layout = QHBoxLayout()
        self._plugin_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self._plugin_buttons_layout.setSpacing(2)
        layout.addLayout(self._plugin_buttons_layout)

        # Keyboard-first: the palette sits in the bar with its key printed on it.
        self.btn_palette = QToolButton()
        self.btn_palette.setText("Ctrl+K")
        self.btn_palette.setToolTip("Command palette: search every action, setting and view (Ctrl+K)")
        self.btn_palette.setObjectName("PaletteButton")
        self.btn_palette.clicked.connect(self.palette_requested.emit)
        self._toolbar_layout.insertWidget(max(0, self._toolbar_layout.count() - 1), self.btn_palette)

        self._element_map: dict[str, list[QWidget]] = {
            "nav_buttons": [self.btn_back, self.btn_forward, self.btn_up, self.btn_home, self.btn_refresh],
            "location_bar": [self._loc_stack, self.btn_edit_loc],
            "view_switcher": list(self._view_buttons.values()),
            "split_view": [self.btn_split],
            "hidden_toggle": [self.btn_hidden],
            "zoxide": [self.btn_zoxide],
            "search": [self.btn_search],
            "convert": [self.btn_convert],
            "batch": [self.btn_batch],
            "hotkeys": [self.btn_hotkeys],
            "settings": [self.btn_settings],
            "command_palette": [self.btn_palette],
            "layout_editor": [self.btn_layout_edit],
        }
        self.apply_pack_icons()

    def _overflow_buttons(self) -> list[QToolButton]:
        """Buttons that live in the more menu instead of the bar."""
        return [
            self.btn_split,
            self.btn_hidden,
            self.btn_zoxide,
            self.btn_convert,
            self.btn_batch,
            self.btn_layout_edit,
            self.btn_hotkeys,
            self.btn_settings,
            self._view_buttons["gallery"],
            self._view_buttons["media"],
            self._view_buttons["column"],
            self._view_buttons["tree"],
        ]

    def _menu_toggle(self, menu: QMenu, label: str, btn: QToolButton) -> QAction:
        act = menu.addAction(label)
        act.setCheckable(True)
        act.setChecked(btn.isChecked())
        act.toggled.connect(lambda checked, b=btn: b.setChecked(checked))
        slot = lambda checked, a=act: a.setChecked(checked)
        btn.toggled.connect(slot)
        self._overflow_conns.append((btn.toggled, slot))
        return act

    def _menu_click(self, menu: QMenu, label: str, btn: QToolButton) -> QAction:
        act = menu.addAction(label)
        # Carry the button's own pack icon into the menu when it has one.
        if not btn.icon().isNull():
            act.setIcon(btn.icon())
        act.triggered.connect(lambda _=False, b=btn: b.click())
        return act

    def _rebuild_overflow_menu(self) -> None:
        """Keep the overflow menu in step with the configured toolbar elements."""
        menu = getattr(self, "_overflow_menu", None)
        if menu is None:
            return
        # Rebuilding deletes the old actions; drop their connections first so a
        # button toggle cannot reach a deleted QAction.
        for signal, slot in getattr(self, "_overflow_conns", []):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._overflow_conns = []
        menu.clear()
        enabled = getattr(self, "_elements_cfg", {}) or {}
        if enabled.get("split_view", True):
            self._menu_toggle(menu, "Split view", self.btn_split)
        if enabled.get("hidden_toggle", True):
            self._menu_toggle(menu, "Show hidden files", self.btn_hidden)
        menu.addSeparator()
        for mode_id, label in (
            ("gallery", "Gallery view"),
            ("media", "Media view"),
            ("column", "Column view"),
            ("tree", "Tree view"),
        ):
            self._menu_click(menu, label, self._view_buttons[mode_id])
        menu.addSeparator()
        if enabled.get("zoxide", True):
            self._menu_click(menu, "Zoxide jump", self.btn_zoxide)
        if enabled.get("convert", True):
            self._menu_click(menu, "Convert files (ffc)", self.btn_convert)
        if enabled.get("batch", True):
            self._menu_click(menu, "Batch actions", self.btn_batch)
        menu.addSeparator()
        if enabled.get("layout_editor", True):
            self._menu_toggle(menu, "Layout editor (Ctrl+Shift+E)", self.btn_layout_edit)
        menu.addSeparator()
        if enabled.get("hotkeys", True):
            self._menu_click(menu, "Keyboard shortcuts", self.btn_hotkeys)
        if enabled.get("settings", True):
            self._menu_click(menu, "Settings", self.btn_settings)

    def apply_appearance_config(
        self,
        elements: dict[str, bool] | None = None,
        *,
        show_breadcrumbs: bool = True,
        compact: bool = False,
    ) -> None:
        cfg = elements or {}
        self._elements_cfg = dict(cfg)
        for key, widgets in self._element_map.items():
            vis = bool(cfg.get(key, True))
            for w in widgets:
                w.setVisible(vis)
        # Anything that moved into the more menu must stay out of the bar even
        # when its element is enabled.
        for w in self._overflow_buttons():
            w.hide()

        self._show_breadcrumbs = bool(show_breadcrumbs)
        if not self._show_breadcrumbs:
            self._loc_stack.setCurrentWidget(self.location_edit)
        else:
            clear_focus_safely(self.location_edit)
            self._loc_stack.setCurrentWidget(self.breadcrumbs)

        if compact:
            self._toolbar_layout.setContentsMargins(6, 2, 6, 2)
            self._toolbar_layout.setSpacing(3)
        else:
            self._toolbar_layout.setContentsMargins(8, 5, 8, 5)
            self._toolbar_layout.setSpacing(4)

        self._rebuild_overflow_menu()

    def _tint_toolbar_icons(self, color: Optional[str], tint_icon) -> None:
        """Pack icons are drawn in one color per look, so they never wash out on a dark bar."""
        for button in self.findChildren(QToolButton) + self.findChildren(QPushButton):
            icon = button.icon()
            if icon is None or icon.isNull():
                continue
            if color is None:
                button.setIcon(self._original_icons.get(id(button), icon))
                continue
            if id(button) not in self._original_icons:
                self._original_icons[id(button)] = icon
            size = button.iconSize().width() or 20
            button.setIcon(tint_icon(self._original_icons[id(button)], color, size))

    # ---- layout editing: drag element groups into your own order --------
    def _order_groups(self) -> dict[str, list]:
        """The groups a person can shuffle, with their layout stretch."""
        return {
            "nav_buttons": [(self.btn_back, 0), (self.btn_forward, 0), (self.btn_up, 0), (self.btn_home, 0), (self.btn_refresh, 0)],
            "location_bar": [(self._loc_stack, 1), (self.btn_edit_loc, 0)],
            "view_switcher": [(self._view_buttons[m], 0) for m in ("grid", "detailed", "compact")],
            "inspector": [(self.btn_inspector, 0)],
            "search": [(self.btn_search, 0)],
        }

    def _group_of(self, widget) -> Optional[str]:
        for key, items in self._order_groups().items():
            if any(w is widget for w, _s in items):
                return key
        return None

    def current_order(self) -> list[str]:
        """The visual order of the movable groups, left to right."""
        groups = self._order_groups()
        first_widget = {key: items[0][0] for key, items in groups.items()}
        order: list[str] = []
        for idx in range(self._toolbar_layout.count()):
            w = self._toolbar_layout.itemAt(idx).widget()
            for key, fw in first_widget.items():
                if w is fw and key not in order:
                    order.append(key)
        for key in groups:
            if key not in order:
                order.append(key)
        return order

    def apply_order(self, order: list[str]) -> None:
        """Re-seat the movable groups; unknown and missing keys keep their default place."""
        groups = self._order_groups()
        wanted = [k for k in (order or []) if k in groups]
        wanted += [k for k in groups if k not in wanted]
        layout = self._toolbar_layout
        for items in groups.values():
            for w, _s in items:
                layout.removeWidget(w)
        pos = 0
        for key in wanted:
            for w, stretch in groups[key]:
                layout.insertWidget(pos, w, stretch)
                pos += 1

    def set_layout_editing(self, active: bool) -> None:
        """While the layout editor is open, top-bar groups become drag handles."""
        self._layout_editing = active
        groups = self._order_groups()
        for items in groups.values():
            for w, _s in items:
                if active:
                    w.installEventFilter(self)
                    w.setAcceptDrops(True)
                else:
                    w.removeEventFilter(self)
        if active:
            self._loc_stack.setAcceptDrops(True)
            for w in (self._loc_stack,):
                w.installEventFilter(self)

    def _reorder_drag_source(self):
        return getattr(self, "_reorder_press", None)

    def eventFilter(self, watched, event) -> bool:
        from PySide6.QtCore import QEvent as _QE

        etype = event.type()
        if getattr(self, "_layout_editing", False):
            if etype == _QE.Type.MouseButtonPress:
                self._reorder_press = (watched, event.position().toPoint())
            elif etype == _QE.Type.MouseMove and self._reorder_drag_source():
                source_w, start = self._reorder_drag_source()
                if watched is source_w and (event.position().toPoint() - start).manhattanLength() > 8:
                    key = self._group_of(source_w)
                    if key:
                        from PySide6.QtCore import QMimeData
                        from PySide6.QtGui import QDrag

                        self._reorder_press = None
                        drag = QDrag(source_w)
                        mime = QMimeData()
                        mime.setData("application/x-nookfm-topbar-group", key.encode())
                        drag.setMimeData(mime)
                        drag.exec()
                        return True
            elif etype in (_QE.Type.DragEnter, _QE.Type.DragMove):
                if event.mimeData().hasFormat("application/x-nookfm-topbar-group"):
                    event.acceptProposedAction()
                    return True
            elif etype == _QE.Type.Drop and event.mimeData().hasFormat("application/x-nookfm-topbar-group"):
                source_key = bytes(event.mimeData().data("application/x-nookfm-topbar-group")).decode()
                target_key = self._group_of(watched)
                self._move_group_before(source_key, target_key)
                event.acceptProposedAction()
                return True
            elif etype == _QE.Type.MouseButtonRelease:
                self._reorder_press = None
        return super().eventFilter(watched, event)

    def _move_group_before(self, source_key: str, target_key: Optional[str]) -> None:
        order = [k for k in self.current_order() if k != source_key]
        if source_key not in self._order_groups():
            return
        if target_key and target_key in order:
            order.insert(order.index(target_key), source_key)
        else:
            order.append(source_key)
        self.apply_order(order)
        self.topbar_order_changed.emit(order)

    def apply_look(self, config) -> None:
        """Take the toolbar's look from the look registry (Hearth or Classic today)."""
        from nookfm.design.parts import ATLAS_COLORS, ATLAS_COLORS_DARK, atlas_qss_for, part_style, set_style_if_changed, theme_is_dark, tint_icon

        look = part_style(config, "toolbar")
        if look == "atlas":
            dark = theme_is_dark(config)
            colors = ATLAS_COLORS_DARK if dark else ATLAS_COLORS
            self.setObjectName("TopBar")
            self.setAttribute(Qt.WA_StyledBackground, True)
            set_style_if_changed(self, atlas_qss_for(config, "toolbar"))
            self._toolbar_layout.setContentsMargins(10, 6, 10, 6)
            self._toolbar_layout.setSpacing(8)
            self.setMinimumHeight(44)
            self._tint_toolbar_icons(colors["text"], tint_icon)
        else:
            self.setObjectName("ToolbarFrame")
            set_style_if_changed(self, "")
            self.setMinimumHeight(0)
            # Pack icons are drawn light; on a light theme the classic bar needs them dark.
            self._tint_toolbar_icons(None if theme_is_dark(config) else "#2e3436", tint_icon)
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    def set_path(self, path: Path, special_label: Optional[str] = None) -> None:
        self.location_edit.setText(str(path))
        if special_label:
            self._loc_stack.setCurrentWidget(self.location_edit)
            self.location_edit.setText(special_label)
        elif self._show_breadcrumbs:
            clear_focus_safely(self.location_edit)
            self.breadcrumbs.set_path(path)
            self._loc_stack.setCurrentWidget(self.breadcrumbs)
        else:
            self._loc_stack.setCurrentWidget(self.location_edit)

    def set_nav_state(self, can_back: bool, can_forward: bool, can_up: bool) -> None:
        self.btn_back.setEnabled(can_back)
        self.btn_forward.setEnabled(can_forward)
        self.btn_up.setEnabled(can_up)

    def _symbol(self, btn: QToolButton, action: str, text: str, size: int = 18) -> None:
        """Pack icon when the active pack has one, otherwise the plain symbol or word."""
        icon = action_icon(action, size)
        self._original_icons.pop(id(btn), None)  # a new pack icon replaces any cached original
        if icon is not None and not icon.isNull():
            btn.setIcon(icon)
            btn.setIconSize(QSize(size, size))
            btn.setText("")
        else:
            btn.setIcon(QIcon())
            btn.setText(text)

    def apply_pack_icons(self) -> None:
        """Prefer the icon pack for every toolbar action; glyphs stay as the fallback."""
        pairs = [
            (self.btn_back, "back", "←"),
            (self.btn_forward, "forward", "→"),
            (self.btn_up, "up", "↑"),
            (self.btn_home, "home", "⌂"),
            (self.btn_refresh, "refresh", "↻"),
            (self.btn_edit_loc, "edit_location", glyph("edit", "Edit")),
            (self.btn_split, "split", "◫"),
            (self.btn_hidden, "hidden", ".*"),
            (self.btn_zoxide, "zoxide", "z"),
            (self.btn_inspector, "inspector", "▤"),
            (self.btn_search, "search", "⌕"),
            (self.btn_hotkeys, "hotkeys", "⌨"),
            (self.btn_settings, "settings", glyph("settings", "Settings")),
            (self.btn_more, "more", "⋯"),
            (self.btn_convert, "convert", "ffc"),
            (self.btn_batch, "batch", "Batch"),
        ]
        view_pairs = [
            ("grid", "grid", glyph("grid", "Grid")),
            ("detailed", "list", glyph("list", "List")),
            ("compact", "compact", glyph("menu", "Compact")),
            ("gallery", "gallery", glyph("image", "Gallery")),
            ("media", "media", glyph("image", "Media")),
            ("column", "column", glyph("columns", "Columns")),
            ("tree", "tree", glyph("tree", "Tree")),
        ]
        for mode_id, action, text in view_pairs:
            btn = self._view_buttons.get(mode_id)
            if btn is not None:
                self._symbol(btn, action, text)
        for btn, action, text in pairs:
            if btn is not None:
                self._symbol(btn, action, text)

    def set_view_mode(self, mode: str) -> None:
        for mid, btn in self._view_buttons.items():
            btn.setChecked(mid == mode)

    def set_split_active(self, active: bool) -> None:
        self.btn_split.setChecked(bool(active))

    def focus_location_edit(self) -> None:
        self._loc_stack.setCurrentWidget(self.location_edit)
        self.location_edit.setFocus()
        self.location_edit.selectAll()

    def toggle_location_edit(self) -> None:
        if self._loc_stack.currentWidget() is self.location_edit:
            clear_focus_safely(self.location_edit)
            if self._show_breadcrumbs:
                self._loc_stack.setCurrentWidget(self.breadcrumbs)
        else:
            self.focus_location_edit()

    def _update_location_completions(self, text: str) -> None:
        self._loc_completer_model.setStringList(_path_completions(text))

    def _on_location_entered(self) -> None:
        raw = self.location_edit.text().strip()
        if raw.startswith("z:"):
            self.zoxide_requested.emit()
            return
        from nookfm.ui import web_tab

        if web_tab.is_web_address(raw):
            clear_focus_safely(self.location_edit)
            if self._show_breadcrumbs:
                self._loc_stack.setCurrentWidget(self.breadcrumbs)
            self.url_requested.emit(raw)
            return
        target = Path(raw).expanduser()
        clear_focus_safely(self.location_edit)
        if self._show_breadcrumbs:
            self._loc_stack.setCurrentWidget(self.breadcrumbs)
        self.navigate_requested.emit(target)

    def set_plugin_actions(self, actions: list, get_context_fn) -> None:
        while self._plugin_buttons_layout.count():
            item = self._plugin_buttons_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for act in actions:
            btn = QToolButton()
            btn.setText(act.label)
            btn.setToolTip(act.tooltip)
            btn.clicked.connect(lambda _=False, a=act: a.callback(*get_context_fn()))
            self._plugin_buttons_layout.addWidget(btn)
