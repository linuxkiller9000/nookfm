"""Multi-tab bar, collapsible single-tab host, and Zen-inspired vertical tabs rail."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.ui.dnd import create_spring_hover_controller_qt, extract_local_paths_from_mime
from nookfm.ui.layouts import should_collapse_tab_bar
from nookfm.ui.qt_safety import clear_focus_safely
from nookfm.ui.glyphs import glyph

_SpringHoverController = create_spring_hover_controller_qt()


@dataclass
class TabState:
    path: Path
    pinned: bool = False
    view_mode: str = "grid"
    is_trash: bool = False
    is_recent: bool = False


class NookTabBar(QTabBar):
    """Custom tab bar supporting reordering, pinning, closing last tab to exit, and D&D."""

    new_tab_requested = Signal()
    duplicate_tab_requested = Signal(int)
    close_tab_requested = Signal(int)
    close_other_tabs_requested = Signal(int)
    reopen_closed_requested = Signal()
    pin_tab_toggled = Signal(int)
    copy_tab_path_requested = Signal(int)
    files_dropped_on_tab = Signal(list, int, str)  # paths, tab_idx, mode
    tab_count_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMovable(True)
        self.setTabsClosable(True)
        self.setExpanding(False)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setDocumentMode(True)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self._menu_open = False
        self._spring_enabled_fn = lambda: True
        self._spring_delay_fn = lambda: 650
        self._spring_hover = _SpringHoverController(
            self,
            lambda: self._spring_delay_fn(),
            self._on_spring_hover_tab,
        )

    def set_spring_hover_config(self, enabled_fn, delay_fn) -> None:
        self._spring_enabled_fn = enabled_fn
        self._spring_delay_fn = delay_fn

    def _on_spring_hover_tab(self, _key: object, idx: object) -> None:
        if not self._spring_enabled_fn():
            return
        if isinstance(idx, int) and 0 <= idx < self.count() and idx != self.currentIndex():
            self.setCurrentIndex(idx)

    def is_menu_open(self) -> bool:
        return self._menu_open

    def is_tab_pinned(self, index: int) -> bool:
        if not (0 <= index < self.count()):
            return False
        return bool(self.tabData(index))

    def set_tab_pinned(self, index: int, pinned: bool) -> None:
        if 0 <= index < self.count():
            self.setTabData(index, bool(pinned))

    def tabInserted(self, index: int) -> None:
        super().tabInserted(index)
        self.tab_count_changed.emit(self.count())

    def tabRemoved(self, index: int) -> None:
        super().tabRemoved(index)
        self.tab_count_changed.emit(self.count())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            idx = self.tabAt(event.position().toPoint())
            if idx >= 0:
                self.close_tab_requested.emit(idx)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            idx = self.tabAt(event.position().toPoint())
            if idx >= 0:
                if self._spring_enabled_fn() and idx != self.currentIndex():
                    self._spring_hover.arm(idx, idx)
                else:
                    self._spring_hover.cancel()
                event.acceptProposedAction()
                return
        self._spring_hover.cancel()
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._spring_hover.cancel()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._spring_hover.cancel()
        if event.mimeData().hasUrls():
            idx = self.tabAt(event.position().toPoint())
            paths = extract_local_paths_from_mime(event.mimeData())
            if idx >= 0 and paths:
                mods = QApplication.keyboardModifiers()
                op = "symlink" if mods & Qt.KeyboardModifier.AltModifier else ("copy" if mods & Qt.KeyboardModifier.ControlModifier else "auto")
                self.files_dropped_on_tab.emit(paths, idx, op)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _show_context_menu(self, pos: QPoint) -> None:
        idx = self.tabAt(pos)
        menu = QMenu(self)

        act_new = menu.addAction("New Tab")
        act_new.triggered.connect(self.new_tab_requested.emit)

        if idx >= 0:
            act_dup = menu.addAction("Duplicate Tab")
            act_dup.triggered.connect(lambda: self.duplicate_tab_requested.emit(idx))

            is_pinned = self.is_tab_pinned(idx)
            act_pin = menu.addAction("Unpin Tab" if is_pinned else "Pin Tab")
            act_pin.triggered.connect(lambda: self.pin_tab_toggled.emit(idx))

            act_copy = menu.addAction("Copy Tab Path")
            act_copy.triggered.connect(lambda: self.copy_tab_path_requested.emit(idx))

            menu.addSeparator()

            close_label = "Close Tab (Closes Window)" if self.count() <= 1 else "Close Tab"
            act_close = menu.addAction(close_label)
            act_close.setEnabled(not is_pinned)
            act_close.triggered.connect(lambda: self.close_tab_requested.emit(idx))

            act_close_others = menu.addAction("Close Other Tabs")
            act_close_others.setEnabled(self.count() > 1)
            act_close_others.triggered.connect(lambda: self.close_other_tabs_requested.emit(idx))

        menu.addSeparator()
        act_reopen = menu.addAction("Reopen Closed Tab")
        act_reopen.triggered.connect(self.reopen_closed_requested.emit)

        self._menu_open = True
        try:
            menu.exec(self.mapToGlobal(pos))
        finally:
            self._menu_open = False


class CollapsibleTabHost(QFrame):
    """Wraps NookTabBar so single-tab state collapses into a hover-reveal strip."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TabHostFrame")
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        self._auto_collapse = True
        self._hovered = False
        self._collapse_delay_ms = 220
        self._layout_allows_bar = True

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.timeout.connect(self._on_collapse_timeout)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Thin hover strip shown only when single-tab is collapsed
        self._hover_strip = QFrame()
        self._hover_strip.setObjectName("SingleTabHoverStrip")
        self._hover_strip.setFixedHeight(7)
        self._hover_strip.setMouseTracking(True)
        self._hover_strip.setAcceptDrops(True)
        self._hover_strip.setToolTip("1 tab open — hover to reveal tab bar (close tab to quit)")

        strip_lay = QHBoxLayout(self._hover_strip)
        strip_lay.setContentsMargins(0, 2, 0, 2)
        strip_lay.setSpacing(0)
        strip_pill = QFrame()
        strip_pill.setObjectName("SingleTabHoverPill")
        strip_pill.setFixedSize(56, 3)
        strip_lay.addStretch(1)
        strip_lay.addWidget(strip_pill)
        strip_lay.addStretch(1)

        self._row = QWidget()
        row_lay = QHBoxLayout(self._row)
        row_lay.setContentsMargins(4, 0, 4, 0)
        row_lay.setSpacing(4)

        self.tab_bar = NookTabBar(self._row)
        self.tab_bar.installEventFilter(self)
        self.btn_new_tab = QToolButton()
        self.btn_new_tab.setText("+")
        self.btn_new_tab.setToolTip("New Tab (Ctrl+T)")
        self.btn_new_tab.clicked.connect(self.tab_bar.new_tab_requested.emit)

        row_lay.addWidget(self.tab_bar, 1)
        row_lay.addWidget(self.btn_new_tab)

        outer.addWidget(self._hover_strip)
        outer.addWidget(self._row)

        self.tab_bar.tab_count_changed.connect(lambda _n: self.sync_collapse_state())
        self.sync_collapse_state()

    def set_auto_collapse(self, enabled: bool, delay_ms: int = 220) -> None:
        self._auto_collapse = bool(enabled)
        self._collapse_delay_ms = max(40, int(delay_ms))
        self.sync_collapse_state()

    def set_layout_visible(self, visible: bool) -> None:
        self._layout_allows_bar = bool(visible)
        self.setVisible(self._layout_allows_bar)
        if self._layout_allows_bar:
            self.sync_collapse_state()

    def is_collapsed(self) -> bool:
        return (
            should_collapse_tab_bar(self.tab_bar.count(), self._auto_collapse)
            and not self._hovered
            and not self.tab_bar.is_menu_open()
        )

    def sync_collapse_state(self) -> None:
        collapsed = self.is_collapsed()
        if collapsed:
            clear_focus_safely(self._row)
            self._row.hide()
            self._hover_strip.show()
            if self.height() != 7:
                self.setFixedHeight(7)
        else:
            self._hover_strip.hide()
            self._row.show()
            h = max(32, self.tab_bar.sizeHint().height() + 2)
            if self.height() != h:
                self.setFixedHeight(h)

    def _expand_on_hover(self) -> None:
        self._collapse_timer.stop()
        if not self._hovered:
            self._hovered = True
            self.sync_collapse_state()

    def _schedule_collapse(self) -> None:
        if should_collapse_tab_bar(self.tab_bar.count(), self._auto_collapse):
            self._collapse_timer.start(self._collapse_delay_ms)

    def _on_collapse_timeout(self) -> None:
        if self.underMouse() or self.tab_bar.is_menu_open():
            return
        self._hovered = False
        self.sync_collapse_state()

    def enterEvent(self, event) -> None:
        self._expand_on_hover()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._schedule_collapse()
        super().leaveEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self._expand_on_hover()
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._schedule_collapse()
        super().dragLeaveEvent(event)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.tab_bar:
            if event.type() in (QEvent.Type.Enter, QEvent.Type.DragEnter):
                self._expand_on_hover()
            elif event.type() in (QEvent.Type.Leave, QEvent.Type.DragLeave):
                self._schedule_collapse()
        return super().eventFilter(watched, event)


class _VerticalTabRow(QFrame):
    """Single clickable/droppable vertical tab entry for Zen-inspired sidebar tab rails."""

    clicked = Signal(int)
    close_clicked = Signal(int)
    files_dropped = Signal(list, int, str)
    context_requested = Signal(int, QPoint)
    drag_hovered = Signal(int)
    drag_left = Signal()

    def __init__(
        self,
        index: int,
        label: str,
        tooltip: str,
        active: bool,
        pinned: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._index = index
        self._active = active
        self._pinned = pinned
        self.setObjectName("VerticalTabRowActive" if active else "VerticalTabRow")
        self.setAcceptDrops(True)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 3, 4, 3)
        lay.setSpacing(4)

        prefix = f"{glyph('pin')} " if pinned else ""
        self._title = QLabel(f"{prefix}{label}")
        self._title.setMinimumWidth(40)
        lay.addWidget(self._title, 1)

        self._btn_close = QToolButton()
        self._btn_close.setText("×")
        self._btn_close.setFixedSize(18, 18)
        self._btn_close.setToolTip("Close tab" if not pinned else "Unpin tab first to close")
        self._btn_close.clicked.connect(lambda: self.close_clicked.emit(self._index))
        lay.addWidget(self._btn_close)

    def update_state(self, index: int, label: str, tooltip: str, active: bool, pinned: bool) -> None:
        self._index = index
        self._pinned = pinned
        self.setToolTip(tooltip)
        prefix = f"{glyph('pin')} " if pinned else ""
        self._title.setText(f"{prefix}{label}")
        self._btn_close.setToolTip("Close tab" if not pinned else "Unpin tab first to close")
        if self._active != active:
            self._active = active
            self.setObjectName("VerticalTabRowActive" if active else "VerticalTabRow")
            try:
                self.style().unpolish(self)
                self.style().polish(self)
            except Exception:
                pass

    def mousePressEvent(self, event) -> None:
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.context_requested.emit(self._index, event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        if self.rect().contains(pos):
            if event.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit(self._index)
                event.accept()
                return
            if event.button() == Qt.MouseButton.MiddleButton:
                self.close_clicked.emit(self._index)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self.drag_hovered.emit(self._index)
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self.drag_hovered.emit(self._index)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self.drag_left.emit()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.drag_left.emit()
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            mods = QApplication.keyboardModifiers()
            op = "symlink" if mods & Qt.KeyboardModifier.AltModifier else ("copy" if mods & Qt.KeyboardModifier.ControlModifier else "auto")
            self.files_dropped.emit(paths, self._index, op)
            event.acceptProposedAction()


class VerticalTabsRail(QFrame):
    """Zen-inspired vertical tabs rail placed in the left sidebar with single-tab collapse & hover reveal."""

    tab_selected = Signal(int)
    new_tab_requested = Signal()
    close_tab_requested = Signal(int)
    duplicate_tab_requested = Signal(int)
    close_other_tabs_requested = Signal(int)
    reopen_closed_requested = Signal()
    pin_tab_toggled = Signal(int)
    copy_tab_path_requested = Signal(int)
    files_dropped_on_tab = Signal(list, int, str)
    web_tab_selected = Signal(int)
    web_tab_close_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("VerticalTabsRail")
        self._web_titles: list[tuple[str, str]] = []
        self._web_active = -1  # index of the shown web tab, -1 while the files are shown
        self._web_rows: list[_VerticalTabRow] = []
        self.setMouseTracking(True)
        self.setAcceptDrops(True)

        self._tabs_snapshot: list[tuple[str, str, bool]] = []
        self._current_index = 0
        self._auto_collapse = True
        self._hovered = False
        self._collapse_delay_ms = 220

        self._spring_enabled_fn = lambda: True
        self._spring_delay_fn = lambda: 650
        self._spring_hover = _SpringHoverController(
            self,
            lambda: self._spring_delay_fn(),
            self._on_spring_hover_tab,
        )

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.timeout.connect(self._on_collapse_timeout)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(3)

        self._rows: list[_VerticalTabRow] = []

        self._hover_handle = QFrame()
        self._hover_handle.setObjectName("SingleTabHoverStrip")
        self._hover_handle.setFixedHeight(14)
        self._hover_handle.setToolTip("1 tab open — hover to expand Zen tabs rail")
        h_lay = QHBoxLayout(self._hover_handle)
        h_lay.setContentsMargins(4, 0, 4, 0)
        h_lbl = QLabel("tabs · hover")
        h_lbl.setObjectName("MutedLabel")
        h_lbl.setStyleSheet("font-size: 7.5pt;")
        h_lay.addWidget(h_lbl)
        h_lay.addStretch(1)

        self._body = QWidget()
        body_lay = QVBoxLayout(self._body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(3)

        head = QHBoxLayout()
        head.setContentsMargins(4, 0, 2, 0)
        hdr_lbl = QLabel("TABS")
        hdr_lbl.setObjectName("SectionHeader")
        self.btn_new = QToolButton()
        self.btn_new.setText("+")
        self.btn_new.setToolTip("New Tab (Ctrl+T)")
        self.btn_new.clicked.connect(self.new_tab_requested.emit)
        head.addWidget(hdr_lbl, 1)
        head.addWidget(self.btn_new)
        body_lay.addLayout(head)

        self._rows_host = QWidget()
        self._rows_lay = QVBoxLayout(self._rows_host)
        self._rows_lay.setContentsMargins(0, 0, 0, 0)
        self._rows_lay.setSpacing(2)
        body_lay.addWidget(self._rows_host)

        outer.addWidget(self._hover_handle)
        outer.addWidget(self._body)

    def set_spring_hover_config(self, enabled_fn, delay_fn) -> None:
        self._spring_enabled_fn = enabled_fn
        self._spring_delay_fn = delay_fn

    def _on_spring_hover_tab(self, _key: object, idx: object) -> None:
        if not self._spring_enabled_fn():
            return
        if isinstance(idx, int) and 0 <= idx < len(self._tabs_snapshot) and idx != self._current_index:
            self.tab_selected.emit(idx)

    def _on_row_drag_hovered(self, idx: int) -> None:
        if self._spring_enabled_fn() and idx != self._current_index:
            self._spring_hover.arm(idx, idx)
        else:
            self._spring_hover.cancel()

    def set_auto_collapse(self, enabled: bool, delay_ms: int = 220) -> None:
        self._auto_collapse = bool(enabled)
        self._collapse_delay_ms = max(40, int(delay_ms))
        self._sync_collapse()

    def set_tabs(self, tabs: list[TabState], current_index: int) -> None:
        self._tabs_snapshot = [
            (t.path.name or "/", str(t.path), t.pinned) for t in tabs
        ]
        self._current_index = current_index

        needed = len(self._tabs_snapshot)
        while len(self._rows) > needed:
            row = self._rows.pop()
            self._rows_lay.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()

        for idx, (label, tip, pinned) in enumerate(self._tabs_snapshot):
            active = idx == current_index and self._web_active < 0
            if idx < len(self._rows):
                self._rows[idx].update_state(idx, label, tip, active, pinned)
            else:
                row = _VerticalTabRow(idx, label, tip, active, pinned, self._rows_host)
                row.clicked.connect(self.tab_selected.emit)
                row.close_clicked.connect(self.close_tab_requested.emit)
                row.files_dropped.connect(self.files_dropped_on_tab.emit)
                row.context_requested.connect(self._show_row_menu)
                row.drag_hovered.connect(self._on_row_drag_hovered)
                row.drag_left.connect(self._spring_hover.cancel)
                self._rows.append(row)
                self._rows_lay.addWidget(row)

        self._sync_collapse()

    def set_web_tabs(self, tabs: list[tuple[str, str]], active: int = -1) -> None:
        """Web tabs (title, address) listed under the folder tabs. `active` is the shown one, -1 when the files are shown."""
        self._web_titles = list(tabs)
        self._web_active = active if 0 <= active < len(tabs) else -1
        while len(self._web_rows) > len(tabs):
            row = self._web_rows.pop()
            self._rows_lay.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        for idx, (title, url) in enumerate(tabs):
            label = title or url or "New tab"
            is_active = idx == self._web_active
            if idx < len(self._web_rows):
                self._web_rows[idx].update_state(idx, label, url, is_active, False)
            else:
                row = _VerticalTabRow(idx, label, url, is_active, False, self._rows_host)
                row.clicked.connect(self.web_tab_selected.emit)
                row.close_clicked.connect(self.web_tab_close_requested.emit)
                self._web_rows.append(row)
                self._rows_lay.addWidget(row)
        for idx, row in enumerate(self._rows):
            row.update_state(idx, *self._row_texts(idx), idx == self._current_index and self._web_active < 0, self._tabs_snapshot[idx][2])
        self._sync_collapse()

    def _row_texts(self, idx: int) -> tuple[str, str]:
        label, tip, _pinned = self._tabs_snapshot[idx]
        return label, tip

    def _sync_collapse(self) -> None:
        collapsed = should_collapse_tab_bar(len(self._tabs_snapshot) + len(self._web_titles), self._auto_collapse) and not self._hovered
        self._hover_handle.setVisible(collapsed)
        self._body.setVisible(not collapsed)

    def _show_row_menu(self, idx: int, global_pos: QPoint) -> None:
        if not (0 <= idx < len(self._tabs_snapshot)):
            return
        _lbl, _tip, pinned = self._tabs_snapshot[idx]
        menu = QMenu(self)
        act_new = menu.addAction("New Tab")
        act_new.triggered.connect(self.new_tab_requested.emit)
        act_dup = menu.addAction("Duplicate Tab")
        act_dup.triggered.connect(lambda: self.duplicate_tab_requested.emit(idx))
        act_pin = menu.addAction("Unpin Tab" if pinned else "Pin Tab")
        act_pin.triggered.connect(lambda: self.pin_tab_toggled.emit(idx))
        act_copy = menu.addAction("Copy Tab Path")
        act_copy.triggered.connect(lambda: self.copy_tab_path_requested.emit(idx))
        menu.addSeparator()
        close_lbl = "Close Tab (Closes Window)" if len(self._tabs_snapshot) <= 1 else "Close Tab"
        act_close = menu.addAction(close_lbl)
        act_close.setEnabled(not pinned)
        act_close.triggered.connect(lambda: self.close_tab_requested.emit(idx))
        act_other = menu.addAction("Close Other Tabs")
        act_other.setEnabled(len(self._tabs_snapshot) > 1)
        act_other.triggered.connect(lambda: self.close_other_tabs_requested.emit(idx))
        menu.addSeparator()
        act_reopen = menu.addAction("Reopen Closed Tab")
        act_reopen.triggered.connect(self.reopen_closed_requested.emit)
        menu.exec(global_pos)

    def _on_collapse_timeout(self) -> None:
        if not self.underMouse():
            self._hovered = False
            self._sync_collapse()

    def enterEvent(self, event) -> None:
        self._collapse_timer.stop()
        if not self._hovered:
            self._hovered = True
            self._sync_collapse()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if should_collapse_tab_bar(len(self._tabs_snapshot) + len(self._web_titles), self._auto_collapse):
            self._collapse_timer.start(self._collapse_delay_ms)
        super().leaveEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self._collapse_timer.stop()
            self._hovered = True
            self._sync_collapse()
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._spring_hover.cancel()
        if should_collapse_tab_bar(len(self._tabs_snapshot), self._auto_collapse):
            self._collapse_timer.start(self._collapse_delay_ms)
        super().dragLeaveEvent(event)
