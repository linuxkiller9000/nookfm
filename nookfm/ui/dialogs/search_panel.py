"""s-search UI panel: debounced live search, filters, saved searches, history, and batch actions."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import format_size
from nookfm.search.engine import SearchReport
from nookfm.search.filters import SearchMode, SearchQuery
from nookfm.search.providers import SearchHit
from nookfm.tasks.manager import TaskContext
from nookfm.ui.dnd import make_uri_mime_data
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit
from nookfm.ui.glyphs import glyph


class _DraggableResultsList(QListWidget):
    """Search results list supporting drag-out to folders, tabs, sidebars, Trash, and ffc."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list"]

    def mimeData(self, items: list[QListWidgetItem]):
        paths = [Path(it.data(Qt.ItemDataRole.UserRole)) for it in items if it.data(Qt.ItemDataRole.UserRole)]
        return make_uri_mime_data(paths)


class SearchPanel(QFrame):
    """Collapsible s-search drawer anchored above the center file view."""

    url_requested = Signal(str)
    open_result_requested = Signal(Path)
    reveal_requested = Signal(Path)
    convert_requested = Signal(list)
    batch_requested = Signal(list)
    closed = Signal()
    _report_ready = Signal()

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self.setObjectName("Card")
        self._core = core
        self._current_dir = Path.home()
        self._selected_dir: Optional[Path] = None
        self._active_task_id: Optional[str] = None
        self._pending_report: Optional[SearchReport] = None
        self._hits: list[SearchHit] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        # Row 1: query bar + mode + scope + buttons
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("s-search filenames or file contents...")
        self.query_edit.textChanged.connect(self._schedule_search)
        self.query_edit.returnPressed.connect(self._activate_first_result)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Filenames (fd)", SearchMode.FILENAME)
        self.mode_combo.addItem("Contents (rg)", SearchMode.CONTENT)
        self.mode_combo.addItem("Both", SearchMode.BOTH)

        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Current Folder", "current")
        self.scope_combo.addItem("Selected Folder", "selected")
        self.scope_combo.addItem("Home (~)", "home")

        self.btn_search = QPushButton("Search")
        self.btn_search.setObjectName("PrimaryButton")
        self.btn_search.clicked.connect(self.run_search)

        self.btn_save = QPushButton("Save")
        self.btn_save.clicked.connect(self._save_current_search)

        self.btn_saved = QPushButton("Saved / History")
        self.btn_saved.clicked.connect(self._show_saved_menu)

        self.btn_close = QPushButton(glyph("close", "x"))
        self.btn_close.setObjectName("GhostButton")
        self.btn_close.setFixedWidth(28)
        self.btn_close.clicked.connect(self._close)

        self.btn_more = QPushButton("More")
        self.btn_more.setObjectName("GhostButton")
        self.btn_more.setCheckable(True)
        self.btn_more.setToolTip("Show filters: type, size, date, hidden, case, regex")

        for w in (self.query_edit, self.btn_more, self.mode_combo, self.scope_combo, self.btn_search, self.btn_save, self.btn_saved, self.btn_close):
            r1.addWidget(w, 1 if w is self.query_edit else 0)
        lay.addLayout(r1)
        self._advanced_widgets = [self.mode_combo, self.scope_combo, self.btn_search, self.btn_save, self.btn_saved]

        # Row 2: extensions, exclusions, size/date filters, flags
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        self.ext_edit = QLineEdit()
        self.ext_edit.setPlaceholderText("Extensions (e.g. py, md, png)")
        self.ext_edit.setMaximumWidth(180)
        self.excl_edit = QLineEdit(", ".join(core.config.get("search.exclusions", []) or []))
        self.excl_edit.setPlaceholderText("Exclude patterns")
        self.excl_edit.setMaximumWidth(170)

        self.min_kb = QSpinBox()
        self.min_kb.setRange(0, 1_000_000)
        self.min_kb.setPrefix("Min KB: ")
        self.days_spin = QSpinBox()
        self.days_spin.setRange(0, 3650)
        self.days_spin.setPrefix("Days: ")
        self.days_spin.setToolTip("0 = any modified date")

        self.cb_hidden = QCheckBox("Hidden")
        self.cb_hidden.setChecked(bool(core.config.get("search.include_hidden", False)))
        self.cb_case = QCheckBox("Case")
        self.cb_case.setChecked(bool(core.config.get("search.case_sensitive", False)))
        self.cb_regex = QCheckBox("Regex")
        self.cb_regex.setChecked(bool(core.config.get("search.use_regex", False)))
        self.cb_exact = QCheckBox("Exact")

        for w in (self.ext_edit, self.excl_edit, self.min_kb, self.days_spin, self.cb_hidden, self.cb_case, self.cb_regex, self.cb_exact):
            r2.addWidget(w)
        r2.addStretch(1)
        lay.addLayout(r2)
        self._advanced_widgets.extend(
            [self.ext_edit, self.excl_edit, self.min_kb, self.days_spin, self.cb_hidden, self.cb_case, self.cb_regex, self.cb_exact]
        )
        self._filter_row = r2

        # Results list + status
        self._status = QLabel("Ready")
        self._status.setObjectName("SecondaryLabel")
        self._results = _DraggableResultsList()
        self._results.setMaximumHeight(210)
        self._results.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self._results.itemDoubleClicked.connect(self._open_item)
        self._results.itemClicked.connect(self._open_item)
        self._results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._results.customContextMenuRequested.connect(self._on_result_menu)

        lay.addWidget(self._status)
        lay.addWidget(self._results)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.timeout.connect(self.run_search)

        self._report_ready.connect(self._flush_report)
        self.btn_more.toggled.connect(self.set_advanced_visible)
        self.set_advanced_visible(bool(core.config.get("search.show_advanced", False)))
        self.destroyed.connect(self.cleanup)

    def cleanup(self) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        try:
            self._debounce.stop()
        except Exception:
            pass
        if self._active_task_id:
            try:
                self._core.tasks.cancel_task(self._active_task_id)
            except Exception:
                pass
            self._active_task_id = None

    def set_context_dirs(self, current_dir: Path, selected_dir: Optional[Path] = None) -> None:
        self._current_dir = current_dir
        self._selected_dir = selected_dir


    def set_advanced_visible(self, visible: bool) -> None:
        """Quick search shows one box; the filters wait behind More."""
        for widget in getattr(self, "_advanced_widgets", []):
            widget.setVisible(bool(visible))
        if hasattr(self, "btn_more"):
            self.btn_more.setChecked(bool(visible))
        self.query_edit.setPlaceholderText(
            "Search files and folders..."
            if not visible
            else "s-search filenames or file contents..."
        )

    def _activate_first_result(self) -> None:
        """Enter means: take me to the best match. A pasted web address goes to the web tab instead."""
        from nookfm.ui.web_tab import is_web_address

        if is_web_address(self.query_edit.text()):
            self.url_requested.emit(self.query_edit.text().strip())
            return
        if self._results.count():
            self._open_item(self._results.item(0))
        else:
            self.run_search()

    def open_and_focus(self, root_dir: Optional[Path] = None) -> None:
        if root_dir is not None:
            self._current_dir = root_dir
            self.scope_combo.setCurrentIndex(0)
        self.show()
        QTimer.singleShot(0, self._focus_query)

    def _focus_query(self) -> None:
        if is_qt_valid(self) and is_qt_valid(self.query_edit) and self.isVisible():
            self.query_edit.setFocus()
            self.query_edit.selectAll()

    def _close(self) -> None:
        try:
            self._debounce.stop()
        except Exception:
            pass
        if self._active_task_id:
            try:
                self._core.tasks.cancel_task(self._active_task_id)
            except Exception:
                pass
            self._active_task_id = None
        clear_focus_safely(self)
        self.hide()
        self.closed.emit()

    def _schedule_search(self) -> None:
        txt = self.query_edit.text().strip()
        if len(txt) >= 2:
            ms = int(self._core.config.get("search.debounce_ms", 220))
            self._debounce.start(ms)

    def _build_query(self) -> SearchQuery:
        scope = self.scope_combo.currentData()
        if scope == "home":
            root = Path.home()
        elif scope == "selected" and self._selected_dir and self._selected_dir.is_dir():
            root = self._selected_dir
        else:
            root = self._current_dir

        exts = [e.strip() for e in self.ext_edit.text().split(",") if e.strip()]
        excl = [e.strip() for e in self.excl_edit.text().split(",") if e.strip()]
        min_b = self.min_kb.value() * 1024 if self.min_kb.value() > 0 else None
        days = self.days_spin.value() if self.days_spin.value() > 0 else None

        return SearchQuery(
            text=self.query_edit.text(),
            root_dir=root,
            mode=self.mode_combo.currentData(),
            extensions=exts,
            exclusions=excl,
            include_hidden=self.cb_hidden.isChecked(),
            case_sensitive=self.cb_case.isChecked(),
            use_regex=self.cb_regex.isChecked(),
            exact_match=self.cb_exact.isChecked(),
            min_size_bytes=min_b,
            modified_within_days=days,
            max_results=int(self._core.config.get("search.result_limit", 400)),
        )

    def run_search(self) -> None:
        if self._active_task_id:
            self._core.tasks.cancel_task(self._active_task_id)
        query = self._build_query()
        if not query.text.strip() and not query.extensions:
            return
        self._status.setText(f"Searching {query.root_dir}...")

        def _work(ctx: TaskContext):
            return self._core.search.execute(query, ctx=ctx)

        def _done(rec, res):
            if not is_qt_valid(self):
                return
            if rec.task_id == self._active_task_id and isinstance(res, SearchReport):
                self._pending_report = res
                safe_emit(self, self._report_ready)

        rec = self._core.tasks.submit(
            operation="Search",
            title=f"s-search: {query.text or '*'}",
            fn=_work,
            source=str(query.root_dir),
            category="search",
            persist=False,
            retryable=False,
            on_done=_done,
        )
        self._active_task_id = rec.task_id

    def _flush_report(self) -> None:
        if not is_qt_valid(self) or self._pending_report is None:
            return
        rep = self._pending_report
        self._pending_report = None
        self._hits = rep.hits
        self._results.clear()
        for hit in rep.hits:
            loc = f":{hit.line_number}" if hit.line_number else ""
            snip = f"  —  {hit.snippet}" if hit.snippet else ""
            sz = "Folder" if hit.is_dir else format_size(hit.size)
            item = QListWidgetItem(f"{hit.path}{loc}  [{sz}]{snip}")
            item.setData(Qt.ItemDataRole.UserRole, str(hit.path))
            self._results.addItem(item)
        warn = f" · {rep.warnings[0]}" if rep.warnings else ""
        trunc = " (truncated)" if rep.truncated else ""
        self._status.setText(f"{len(rep.hits)} results{trunc} via {rep.backend_used} in {rep.elapsed_ms:.0f} ms{warn}")

    def _open_item(self, item: QListWidgetItem) -> None:
        raw = item.data(Qt.ItemDataRole.UserRole)
        if raw:
            self.open_result_requested.emit(Path(raw))

    def _on_result_menu(self, pos) -> None:
        selected = [Path(it.data(Qt.ItemDataRole.UserRole)) for it in self._results.selectedItems() if it.data(Qt.ItemDataRole.UserRole)]
        if not selected:
            return
        menu = QMenu(self)
        if len(selected) == 1:
            p = selected[0]
            menu.addAction("Open", lambda: self.open_result_requested.emit(p))
            menu.addAction("Reveal in Folder", lambda: self.reveal_requested.emit(p.parent))
        menu.addAction("Copy Path(s)", lambda: self._core.clipboard.copy_text("\n".join(str(p) for p in selected)))
        menu.addAction("Copy Files to Clipboard", lambda: self._core.clipboard.copy_paths(selected, cut=False))
        menu.addAction("Batch Actions (Rename / Move / Copy)...", lambda: self.batch_requested.emit(selected))
        menu.addAction("Convert in ffc...", lambda: self.convert_requested.emit(selected))
        menu.exec(self._results.mapToGlobal(pos))

    def _save_current_search(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Search", "Name for this saved search:")
        if ok and name.strip():
            self._core.search.save_search(name.strip(), self._build_query())

    def _show_saved_menu(self) -> None:
        menu = QMenu(self)
        saved = self._core.search.list_saved_searches()
        if saved:
            sub_s = menu.addMenu("Saved Searches")
            for item in saved:
                sub_s.addAction(item.get("name", "Search"), lambda d=item: self._apply_saved(d))
        hist = self._core.search.get_history()
        if hist:
            sub_h = menu.addMenu("Recent Queries")
            for term in hist[:15]:
                sub_h.addAction(term, lambda t=term: (self.query_edit.setText(t), self.run_search()))
        if not saved and not hist:
            act = menu.addAction("No saved searches or history yet")
            act.setEnabled(False)
        menu.exec(self.btn_saved.mapToGlobal(self.btn_saved.rect().bottomLeft()))

    def _apply_saved(self, data: dict) -> None:
        self.query_edit.setText(data.get("text", ""))
        self.ext_edit.setText(", ".join(data.get("extensions", [])))
        self.cb_hidden.setChecked(bool(data.get("include_hidden", False)))
        self.cb_case.setChecked(bool(data.get("case_sensitive", False)))
        self.cb_regex.setChecked(bool(data.get("use_regex", False)))
        self.run_search()
