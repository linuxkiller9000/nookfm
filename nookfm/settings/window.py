"""Dedicated Settings Center window with live search bar, 11 built-in categories, and plugin pages."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.settings.pages.core_pages import (
    build_appearance_page,
    build_files_page,
    build_general_page,
    build_sidebars_page,
)
from nookfm.settings.pages.feature_pages import (
    build_conversion_page,
    build_operations_page,
    build_search_page,
    build_zoxide_page,
)
from nookfm.settings.pages.system_pages import (
    build_advanced_page,
    build_keyboard_page,
    build_plugins_page,
)
from nookfm.settings.search import SettingSearchRecord, filter_setting_records
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed


class SettingsWindow(QDialog):
    """Comprehensive NookFM Settings Center with live cross-page search."""

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self.setWindowTitle("NookFM Settings Center")
        self.resize(880, 600)

        root = QVBoxLayout(self)
        root.setSpacing(8)

        # Top Search Bar
        search_row = QHBoxLayout()
        search_lbl = QLabel("Search Settings:")
        search_lbl.setObjectName("SecondaryLabel")
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search settings (e.g. layout, zen, top bar, hover, click, ffmpeg, shortcut)...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_count = QLabel("")
        self._search_count.setObjectName("MutedLabel")
        search_row.addWidget(search_lbl)
        search_row.addWidget(self._search_edit, 1)
        search_row.addWidget(self._search_count)
        root.addLayout(search_row)

        body = QHBoxLayout()
        root.addLayout(body, 1)

        self._nav = QListWidget()
        self._nav.setFixedWidth(200)
        self._stack = QStackedWidget()
        body.addWidget(self._nav)
        body.addWidget(self._stack, 1)

        self._scroll_pages: list[QScrollArea] = []
        self._category_titles: list[str] = []
        self._search_records: list[SettingSearchRecord] = []

        categories = [
            ("General", build_general_page),
            ("Appearance", build_appearance_page),
            ("Files & Folders", build_files_page),
            ("Sidebars", build_sidebars_page),
            ("Search (s-search)", build_search_page),
            ("Conversion (ffc)", build_conversion_page),
            ("Operations", build_operations_page),
            ("Zoxide", build_zoxide_page),
            ("Plugins", build_plugins_page),
            ("Keyboard", build_keyboard_page),
            ("Advanced", build_advanced_page),
        ]

        for title, builder in categories:
            page_w = builder(core, self)
            self._add_page(title, page_w)

        for spec in core.plugins.settings_pages():
            try:
                self._add_page(spec.title, spec.widget_factory(self))
            except Exception:
                pass

        # Dedicated search results view added at the end of _stack
        self._results_host = QWidget()
        res_lay = QVBoxLayout(self._results_host)
        res_lay.setContentsMargins(6, 4, 6, 4)
        res_lay.setSpacing(6)
        self._results_header = QLabel("Matching Settings (click any entry to jump directly to it)")
        self._results_header.setObjectName("SecondaryLabel")
        self._results_list = QListWidget()
        self._results_list.itemActivated.connect(self._jump_to_result_item)
        self._results_list.itemClicked.connect(self._jump_to_result_item)
        res_lay.addWidget(self._results_header)
        res_lay.addWidget(self._results_list, 1)
        self._results_stack_idx = self._stack.addWidget(self._results_host)

        self._build_search_index()

        self._nav.currentRowChanged.connect(self._on_nav_row_changed)
        self._search_edit.textChanged.connect(self._on_search_changed)
        self._nav.setCurrentRow(0)

        sc_find = QShortcut(QKeySequence("Ctrl+F"), self)
        sc_find.activated.connect(self._focus_search)

        footer = QHBoxLayout()
        footer.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    def _focus_search(self) -> None:
        self._search_edit.setFocus()
        self._search_edit.selectAll()

    def _add_page(self, title: str, widget: QWidget) -> None:
        cat_idx = len(self._scroll_pages)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(widget)
        self._scroll_pages.append(scroll)
        self._category_titles.append(title)
        self._nav.addItem(title)
        self._stack.addWidget(scroll)

        # Index all settings controls inside this page
        self._index_page_widgets(cat_idx, title, widget)

    def _build_search_index(self) -> None:
        # Deduplicate while preserving discovery order
        seen: set[tuple[int, str]] = set()
        unique: list[SettingSearchRecord] = []
        for rec in self._search_records:
            key = (rec.category_idx, rec.title.strip().lower())
            if not rec.title.strip() or key in seen:
                continue
            seen.add(key)
            unique.append(rec)
        self._search_records = unique

    def _index_page_widgets(self, cat_idx: int, cat_title: str, page: QWidget) -> None:
        def _extract_widget_keywords(w: QWidget | None) -> str:
            if w is None:
                return ""
            parts: list[str] = []
            if isinstance(w, QCheckBox):
                parts.append(w.text())
            elif isinstance(w, QPushButton):
                parts.append(w.text())
            elif isinstance(w, QComboBox):
                parts.extend(w.itemText(i) for i in range(w.count()))
            elif isinstance(w, QLineEdit):
                parts.append(w.placeholderText())
            if w.toolTip():
                parts.append(w.toolTip())
            return " ".join(p for p in parts if p)

        def _walk_layout(layout: QLayout, group_ctx: str = "") -> None:
            if isinstance(layout, QFormLayout):
                for r in range(layout.rowCount()):
                    lbl_item = layout.itemAt(r, QFormLayout.ItemRole.LabelRole)
                    fld_item = layout.itemAt(r, QFormLayout.ItemRole.FieldRole)
                    lbl_w = lbl_item.widget() if lbl_item else None
                    fld_w = fld_item.widget() if fld_item else None
                    lbl_text = lbl_w.text().rstrip(":").strip() if isinstance(lbl_w, QLabel) else ""
                    kw = _extract_widget_keywords(fld_w)
                    target = fld_w or (fld_item.layout() if fld_item else None)
                    if isinstance(fld_w, QCheckBox) and not lbl_text:
                        lbl_text = fld_w.text()
                    elif lbl_text and isinstance(fld_w, QCheckBox):
                        kw = f"{fld_w.text()} {kw}".strip()
                    if not lbl_text and fld_item and fld_item.layout():
                        _walk_layout(fld_item.layout(), group_ctx)
                        continue
                    if lbl_text:
                        self._search_records.append(
                            SettingSearchRecord(
                                category_idx=cat_idx,
                                category_title=cat_title,
                                title=lbl_text,
                                keywords=f"{group_ctx} {kw}".strip(),
                                target_widget=fld_w or lbl_w,
                            )
                        )
                return

            for i in range(layout.count()):
                item = layout.itemAt(i)
                if item.layout() is not None:
                    _walk_layout(item.layout(), group_ctx)
                elif item.widget() is not None:
                    w = item.widget()
                    if isinstance(w, QGroupBox):
                        grp_title = w.title().strip()
                        if grp_title:
                            self._search_records.append(
                                SettingSearchRecord(
                                    category_idx=cat_idx,
                                    category_title=cat_title,
                                    title=grp_title,
                                    keywords=group_ctx,
                                    target_widget=w,
                                )
                            )
                        if w.layout() is not None:
                            _walk_layout(w.layout(), f"{group_ctx} {grp_title}".strip())
                    elif isinstance(w, QCheckBox):
                        self._search_records.append(
                            SettingSearchRecord(
                                category_idx=cat_idx,
                                category_title=cat_title,
                                title=w.text(),
                                keywords=f"{group_ctx} {w.toolTip()}".strip(),
                                target_widget=w,
                            )
                        )
                    elif isinstance(w, QTableWidget):
                        for row in range(w.rowCount()):
                            it0 = w.item(row, 0)
                            it1 = w.item(row, 1)
                            if it0 is not None:
                                seq = it1.text() if it1 is not None else ""
                                self._search_records.append(
                                    SettingSearchRecord(
                                        category_idx=cat_idx,
                                        category_title=cat_title,
                                        title=f"Shortcut: {it0.text()}",
                                        keywords=f"keyboard hotkey {seq}",
                                        target_widget=w,
                                    )
                                )
                    elif w.layout() is not None:
                        _walk_layout(w.layout(), group_ctx)

        if page.layout() is not None:
            _walk_layout(page.layout())

    def _on_nav_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._scroll_pages):
            self._stack.setCurrentIndex(row)

    def _on_search_changed(self, text: str) -> None:
        q = text.strip()
        if not q:
            self._search_count.setText("")
            for i, title in enumerate(self._category_titles):
                item = self._nav.item(i)
                if item is not None:
                    item.setText(title)
                    item.setHidden(False)
            cur = max(0, self._nav.currentRow())
            self._stack.setCurrentIndex(cur)
            return

        matches = filter_setting_records(self._search_records, q)
        counts_by_cat: dict[int, int] = {}
        for rec in matches:
            counts_by_cat[rec.category_idx] = counts_by_cat.get(rec.category_idx, 0) + 1

        for i, title in enumerate(self._category_titles):
            item = self._nav.item(i)
            if item is None:
                continue
            n = counts_by_cat.get(i, 0)
            cat_match = q.lower() in title.lower()
            item.setText(f"{title} ({n})" if n else title)
            item.setHidden(not (n > 0 or cat_match))

        self._results_list.clear()
        for rec in matches:
            li = QListWidgetItem(f"[{rec.category_title}]  {rec.title}")
            li.setData(Qt.ItemDataRole.UserRole, rec)
            if rec.keywords:
                li.setToolTip(rec.keywords)
            self._results_list.addItem(li)

        if matches:
            self._results_header.setText(f"Found {len(matches)} matching setting(s) — click to jump:")
        else:
            self._results_header.setText(f"No settings match \"{q}\".")
        self._search_count.setText(f"{len(matches)} match(es)")
        self._stack.setCurrentIndex(self._results_stack_idx)

    def _jump_to_result_item(self, item: QListWidgetItem) -> None:
        rec = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(rec, SettingSearchRecord):
            return
        nav_item = self._nav.item(rec.category_idx)
        if nav_item is not None:
            nav_item.setHidden(False)
        self._nav.setCurrentRow(rec.category_idx)
        self._stack.setCurrentIndex(rec.category_idx)
        scroll = self._scroll_pages[rec.category_idx]
        target = rec.target_widget
        if isinstance(target, QWidget):
            def _focus_target() -> None:
                if is_qt_valid(self) and is_qt_valid(scroll) and is_qt_valid(target):
                    scroll.ensureWidgetVisible(target, 24, 48)
                    target.setFocus()
            QTimer.singleShot(0, _focus_target)

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)

    def closeEvent(self, event) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().closeEvent(event)
