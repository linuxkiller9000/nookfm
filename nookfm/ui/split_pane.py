"""Split View pane container with compact pane header, droppable breadcrumbs, and active state styling."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.ui.file_view import FileAreaWidget
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed
from nookfm.ui.toolbar import BreadcrumbBar
from nookfm.ui.glyphs import glyph


class SplitPaneWidget(QFrame):
    """Self-contained file pane for Split View: header bar + FileAreaWidget."""

    activated = Signal(str)  # pane_id ("primary" | "secondary")
    navigate_requested = Signal(str, Path)  # pane_id, target_path
    files_dropped_on_header = Signal(str, list, Path, str)  # pane_id, sources, target, op
    swap_requested = Signal()
    sync_other_requested = Signal(str)  # pane_id
    orientation_toggle_requested = Signal()
    close_requested = Signal(str)  # pane_id

    def __init__(self, core: NookCoreApp, pane_id: str, title_label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self.pane_id = pane_id
        self._core = core
        self._active = pane_id == "primary"
        self._header_visible = False
        self._look_config = None
        self._show_breadcrumbs = True
        self._special_label: Optional[str] = None
        self.setObjectName("SplitPaneActive" if self._active else "SplitPaneInactive")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Compact per-pane header (shown only when Split View is enabled)
        self._header = QFrame(self)
        self._header.setObjectName("SplitPaneHeader")
        h_lay = QHBoxLayout(self._header)
        h_lay.setContentsMargins(6, 3, 6, 3)
        h_lay.setSpacing(4)

        self._badge = QLabel(title_label)
        self._badge.setObjectName("ActivePaneBadge" if self._active else "InactivePaneBadge")
        h_lay.addWidget(self._badge)

        self._loc_stack = QStackedWidget(self._header)
        self.breadcrumbs = BreadcrumbBar(self._loc_stack)
        self.breadcrumbs.set_spring_hover_config(
            lambda: bool(self._core.config.get("files.spring_loaded_enabled", True)),
            lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
        )
        self.breadcrumbs.path_clicked.connect(self._on_breadcrumb_clicked)
        self.breadcrumbs.edit_requested.connect(self.focus_location_edit)
        self.breadcrumbs.files_dropped.connect(
            lambda srcs, dst, op: self.files_dropped_on_header.emit(self.pane_id, srcs, dst, op)
        )

        self.location_edit = QLineEdit(self._loc_stack)
        self.location_edit.setPlaceholderText("Enter folder path...")
        self.location_edit.returnPressed.connect(self._on_location_entered)

        self._loc_stack.addWidget(self.breadcrumbs)
        self._loc_stack.addWidget(self.location_edit)
        h_lay.addWidget(self._loc_stack, 1)

        self.btn_edit = QToolButton(self._header)
        self.btn_edit.setText(glyph("edit", "Edit"))
        self.btn_edit.setToolTip("Edit pane location")
        self.btn_edit.clicked.connect(self.toggle_location_edit)

        self.btn_sync = QToolButton(self._header)
        self.btn_sync.setText("⇄")
        self.btn_sync.setToolTip("Swap left/right (or top/bottom) panes")
        self.btn_sync.clicked.connect(self.swap_requested.emit)

        self.btn_mirror = QToolButton(self._header)
        self.btn_mirror.setText("＝")
        self.btn_mirror.setToolTip("Open this folder in the other pane")
        self.btn_mirror.clicked.connect(lambda: self.sync_other_requested.emit(self.pane_id))

        self.btn_orient = QToolButton(self._header)
        self.btn_orient.setText(glyph("layout", "Layout"))
        self.btn_orient.setToolTip("Switch horizontal / vertical split orientation")
        self.btn_orient.clicked.connect(self.orientation_toggle_requested.emit)

        self.btn_close = QToolButton(self._header)
        self.btn_close.setText("×")
        self.btn_close.setToolTip("Close this split pane")
        self.btn_close.clicked.connect(lambda: self.close_requested.emit(self.pane_id))

        for btn in (self.btn_edit, self.btn_sync, self.btn_mirror, self.btn_orient, self.btn_close):
            h_lay.addWidget(btn)

        self._header.hide()
        lay.addWidget(self._header)

        self.file_area = FileAreaWidget(core, self)
        self.file_area.pane_interacted.connect(self._emit_activated)
        lay.addWidget(self.file_area, 1)

        self.destroyed.connect(self.cleanup)

    def _emit_activated(self) -> None:
        self.activated.emit(self.pane_id)

    def _on_breadcrumb_clicked(self, target: Path) -> None:
        self._emit_activated()
        self.navigate_requested.emit(self.pane_id, target)

    def _on_location_entered(self) -> None:
        self._emit_activated()
        raw = self.location_edit.text().strip()
        target = Path(raw).expanduser()
        clear_focus_safely(self.location_edit)
        if self._show_breadcrumbs and not self._special_label:
            self._loc_stack.setCurrentWidget(self.breadcrumbs)
        self.navigate_requested.emit(self.pane_id, target)

    def focus_location_edit(self) -> None:
        self._emit_activated()
        self._loc_stack.setCurrentWidget(self.location_edit)
        self.location_edit.setFocus()
        self.location_edit.selectAll()

    def toggle_location_edit(self) -> None:
        if self._loc_stack.currentWidget() is self.location_edit:
            clear_focus_safely(self.location_edit)
            if self._show_breadcrumbs and not self._special_label:
                self._loc_stack.setCurrentWidget(self.breadcrumbs)
        else:
            self.focus_location_edit()

    def set_header_visible(self, visible: bool) -> None:
        self._header_visible = bool(visible)
        self._header.setVisible(self._header_visible)
        self._repolish()

    def set_orientation_icon(self, orientation: str) -> None:
        # Show the icon representing what clicking toggles toward / current layout
        self.btn_orient.setText(glyph("layout", "Layout"))

    def set_show_breadcrumbs(self, show_breadcrumbs: bool) -> None:
        self._show_breadcrumbs = bool(show_breadcrumbs)
        if not self._show_breadcrumbs or self._special_label:
            self._loc_stack.setCurrentWidget(self.location_edit)
        else:
            self._loc_stack.setCurrentWidget(self.breadcrumbs)

    def set_active(self, active: bool) -> None:
        active_b = bool(active)
        if self._active == active_b:
            return
        self._active = active_b
        self.setObjectName("SplitPaneActive" if active_b else "SplitPaneInactive")
        self._badge.setObjectName("ActivePaneBadge" if active_b else "InactivePaneBadge")
        label = "ACTIVE · PANE 1" if self.pane_id == "primary" else "ACTIVE · PANE 2"
        idle_label = "PANE 1" if self.pane_id == "primary" else "PANE 2"
        self._badge.setText(label if active_b else idle_label)
        self._repolish()

    def apply_look(self, config) -> None:
        """The pane frame takes the file area's look: quiet in Hearth, ringed in Classic."""
        self._look_config = config
        self._build_pane_style()
        self._repolish()

    def _build_pane_style(self) -> None:
        config = getattr(self, "_look_config", None)
        if config is None:
            return
        from nookfm.design.parts import (
            ATLAS_COLORS,
            ATLAS_COLORS_DARK,
            ATLAS_METRICS,
            atlas_qss_for,
            part_style,
            set_style_if_changed,
            theme_is_dark,
        )

        if part_style(config, "files") != "atlas":
            set_style_if_changed(self, "")
            return
        dark = theme_is_dark(config)
        colors = ATLAS_COLORS_DARK if dark else ATLAS_COLORS
        radius = ATLAS_METRICS["radius"]
        # In one-pane mode an accent ring is noise; in split view it is how you see which pane you drive.
        active_edge = colors["accent"] if self._header_visible else colors["hairline"]
        set_style_if_changed(
            self,
            atlas_qss_for(config, "files")
            + f"""
        QFrame#SplitPaneActive {{ background: {colors['surface']};
            border: 1px solid {active_edge}; border-radius: {radius}px; }}
        QFrame#SplitPaneInactive {{ background: {colors['surface']};
            border: 1px solid {colors['hairline']}; border-radius: {radius}px; }}
        QFrame#SplitPaneHeader {{ background: {colors['sidebar']};
            border-bottom: 1px solid {colors['hairline']}; }}
        QLabel#ActivePaneBadge {{ background: {colors['selected']}; color: {colors['text']};
            border-radius: 4px; padding: 2px 6px; font-size: 7.5pt; font-weight: 700; }}
        QLabel#InactivePaneBadge {{ background: transparent; color: {colors['muted']};
            border-radius: 4px; padding: 2px 6px; font-size: 7.5pt; font-weight: 600; }}
        """
        )

    def _repolish(self) -> None:
        if getattr(self, "_look_config", None) is not None:
            self._build_pane_style()
        for w in (self, self._badge):
            try:
                w.style().unpolish(w)
                w.style().polish(w)
            except Exception:
                pass

    def set_path(self, path: Path, special_label: Optional[str] = None) -> None:
        self._special_label = special_label
        self.location_edit.setText(special_label or str(path))
        if special_label or not self._show_breadcrumbs:
            self._loc_stack.setCurrentWidget(self.location_edit)
        else:
            self.breadcrumbs.set_path(path)
            self._loc_stack.setCurrentWidget(self.breadcrumbs)

    def mousePressEvent(self, event) -> None:
        self._emit_activated()
        super().mousePressEvent(event)

    def cleanup(self) -> None:
        mark_destroyed(self)
        if is_qt_valid(getattr(self, "file_area", None)):
            self.file_area.cleanup()
