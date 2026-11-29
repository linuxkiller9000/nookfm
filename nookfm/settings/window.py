"""Dedicated Settings Center window with live search bar, 11 built-in categories, and plugin pages."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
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
    build_git_page,
    build_icons_page,
    build_media_page,
    build_network_page,
    build_custom_actions_page,
    build_shortcuts_page,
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


PAGE_DESCRIPTIONS: dict[str, str] = {
    "General": "How NookFM starts, what it reopens, and the language and date formats it speaks.",
    "Appearance": "Theme, colour, type scale, density and the top bar. Everything visual starts here.",
    "Files & Folders": "Columns, thumbnails, hidden files, sorting and per-folder memory.",
    "Sidebars": "What the left navigation and the right side panel show, and how wide they are.",
    "Search (s-search)": "Default scope, filters and result limits for the search drawer.",
    "Conversion (ffc)": "Defaults for converting files: formats, quality, output folder and collisions.",
    "Operations": "Copy, move, delete, undo and how name clashes are handled.",
    "Custom Actions": "Your own right-click commands, with placeholders for the selection.",
    "Shortcuts": "Every keyboard shortcut, with a keyboard map and conflict warnings.",
    "Git": "Status marks, the branch line and the diff view.",
    "Media": "Video and audio playback: autoplay, volume, looping and which player runs.",
    "Icons": "Icon packs: drop in a folder of SVG or PNG icons and choose it here.",
    "Zoxide": "Jump-to-folder behaviour through zoxide.",
    "Plugins": "Installed plugins and the folders NookFM loads them from.",
    "Keyboard": "Every shortcut, with conflict checks and a reset.",
    "Advanced": "Diagnostics, logging and the escape hatches.",
}

PAGE_KEY_PREFIXES: dict[str, tuple[str, ...]] = {
    "General": ("general",),
    "Appearance": ("appearance",),
    "Files & Folders": ("files",),
    "Sidebars": ("sidebars",),
    "Search (s-search)": ("search",),
    "Conversion (ffc)": ("conversion",),
    "Operations": ("operations",),
    "Custom Actions": ("actions",),
    "Shortcuts": ("shortcuts", "keys", "hotkeys", "bindings", "palette", "command"),
    "Git": ("git",),
    "Media": ("media",),
    "Icons": ("icons",),
    "Zoxide": ("zoxide",),
    "Keyboard": ("shortcuts",),
    "Advanced": ("advanced",),
}


class SettingsWindow(QDialog):
    """Comprehensive NookFM Settings Center with live cross-page search."""

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        from nookfm.settings.staging import StagedConfig, StagedCore

        self._staged = StagedConfig(core.config)
        self._staged.add_listener(self._on_pending_changed)
        page_core = StagedCore(core, self._staged)
        self.setWindowTitle("NookFM Settings Center")
        self.resize(880, 600)

        root = QVBoxLayout(self)
        root.setSpacing(8)

        # Top Search Bar
        title_row = QHBoxLayout()
        title_lbl = QLabel("Settings")
        from nookfm.design.parts import apply_settings_look

        apply_settings_look(core.config, self)
        title_lbl.setObjectName("PageTitle")
        title_row.addWidget(title_lbl)
        title_row.addStretch(1)
        root.addLayout(title_row)

        search_row = QHBoxLayout()
        search_lbl = QLabel("Search")
        search_lbl.setObjectName("MutedLabel")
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
        self._body_layout = body
        root.addLayout(body, 1)

        self._nav = QListWidget()
        self._nav.setObjectName("SettingsNav")
        self._nav.setFixedWidth(210)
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
            ("Custom Actions", build_custom_actions_page),
            ("Shortcuts", build_shortcuts_page),
            ("Git", build_git_page),
            ("Network", build_network_page),
            ("Media", build_media_page),
            ("Icons", build_icons_page),
            ("Zoxide", build_zoxide_page),
            ("Plugins", build_plugins_page),
            ("Keyboard", build_keyboard_page),
            ("Advanced", build_advanced_page),
        ]

        self._page_builders: list[tuple[int, Any]] = []
        self._page_hosts: dict[int, tuple[Any, QWidget]] = {}
        for title, builder in categories:
            page_w = builder(page_core, self)
            self._page_builders.append((len(self._scroll_pages), builder))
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
        from nookfm.design.presets import apply_settings_variant

        apply_settings_variant(core.config, self)

        sc_find = QShortcut(QKeySequence("Ctrl+F"), self)
        sc_find.activated.connect(self._focus_search)

        footer = QHBoxLayout()
        self._pending_label = QLabel("")
        self._pending_label.setObjectName("MutedLabel")
        self._btn_apply = QPushButton("Apply")
        self._btn_apply.setObjectName("PrimaryButton")
        self._btn_apply.setToolTip("Write every pending change at once and restyle once")
        self._btn_apply.clicked.connect(self._apply_pending)
        self._btn_revert = QPushButton("Revert")
        self._btn_revert.setObjectName("GhostButton")
        self._btn_revert.setToolTip("Drop every pending change")
        self._btn_revert.clicked.connect(self._revert_pending)
        self._cb_instant = QCheckBox("Apply changes instantly")
        self._cb_instant.setToolTip("Off: changes wait for Apply. On: every change applies as you make it (can lag).")
        self._cb_instant.setChecked(bool(core.config.get("settings.apply_instantly", False)))
        self._cb_instant.toggled.connect(self._on_instant_toggled)
        footer.addWidget(self._pending_label)
        footer.addWidget(self._cb_instant)
        footer.addStretch(1)
        footer.addWidget(self._btn_revert)
        footer.addWidget(self._btn_apply)
        root.addLayout(footer)
        self._on_pending_changed(0)

        footer = QHBoxLayout()
        self._btn_reset_page = QPushButton("Restore This Page")
        self._btn_reset_page.setObjectName("GhostButton")
        self._btn_reset_page.setToolTip("Put every setting on this page back to its default")
        self._btn_reset_page.clicked.connect(self._reset_current_page)
        self._btn_reset_all = QPushButton("Restore Everything")
        self._btn_reset_all.setObjectName("GhostButton")
        self._btn_reset_all.clicked.connect(self._reset_all_settings)
        footer.addWidget(self._btn_reset_page)
        footer.addWidget(self._btn_reset_all)
        footer.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    # ---- staged changes ------------------------------------------------------
    def _on_pending_changed(self, count: int) -> None:
        if not hasattr(self, "_btn_apply"):
            return
        instant = self._staged.instant
        self._btn_apply.setEnabled(count > 0 and not instant)
        self._btn_revert.setEnabled(count > 0 and not instant)
        if instant:
            self._pending_label.setText("Changes apply instantly")
        elif count:
            self._pending_label.setText(f"Unsaved changes: {count}")
        elif not getattr(self, "_apply_note", ""):
            self._pending_label.setText("")

    def _apply_pending(self) -> float:
        # No repaints while the one restyle runs; the window repaints once at the end.
        owner = self.parentWidget()
        for w in (self, owner):
            if w is not None:
                w.setUpdatesEnabled(False)
        try:
            ms = self._staged.apply()
        finally:
            for w in (self, owner):
                if w is not None and is_qt_valid(w):
                    w.setUpdatesEnabled(True)
        self._apply_note = f"Applied in {ms:.0f} ms"
        self._pending_label.setText(self._apply_note)
        try:
            from nookfm.design.presets import apply_settings_variant

            apply_settings_variant(self._core.config, self)
        except Exception:
            pass
        QTimer.singleShot(4000, self._clear_apply_note)
        self._on_pending_changed(0)
        return ms

    def _clear_apply_note(self) -> None:
        if is_qt_valid(self):
            self._apply_note = ""
            self._on_pending_changed(self._staged.pending_count())

    def _revert_pending(self) -> None:
        self._staged.revert()
        self._apply_note = ""
        # Rebuild the pages so every control shows its saved value again.
        self._rebuild_pages()

    def _on_instant_toggled(self, on: bool) -> None:
        pending = self._staged.pending_count()
        self._core.config.set("settings.apply_instantly", bool(on))
        if on and pending:
            self._staged.apply()
        self._on_pending_changed(self._staged.pending_count())

    def _rebuild_pages(self) -> None:
        """Controls hold their own state, so a revert rebuilds the built-in pages from saved values."""
        row = self._nav.currentRow()
        try:
            from nookfm.settings.staging import StagedCore

            page_core = StagedCore(self._core, self._staged)
            self._search_records = []
            for cat_idx, builder in self._page_builders:
                host_lay, old = self._page_hosts[cat_idx]
                host_lay.removeWidget(old)
                old.setParent(None)
                old.deleteLater()
                fresh = builder(page_core, self)
                host_lay.addWidget(fresh, 1)
                self._page_hosts[cat_idx] = (host_lay, fresh)
                self._index_page_widgets(cat_idx, self._category_titles[cat_idx], fresh)
            self._build_search_index()
        except Exception:
            pass
        self._nav.setCurrentRow(max(0, row))

    def _focus_search(self) -> None:
        self._search_edit.setFocus()
        self._search_edit.selectAll()

    def _reset_keys(self, prefixes: tuple[str, ...]) -> int:
        """Set every matching key back to its shipped default; returns how many."""
        from nookfm.core.config import default_config

        defaults = default_config()
        flat: dict[str, Any] = {}

        def walk(node: Any, path: str) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{path}.{k}" if path else str(k))
            else:
                flat[path] = node

        walk(defaults, "")
        changed = 0
        for key, value in flat.items():
            if not any(key == p or key.startswith(p + ".") or key.startswith(p) for p in prefixes):
                continue
            if self._core.config.get(key) != value:
                self._core.config.set(key, value)
                changed += 1
        return changed

    def _current_title(self) -> str:
        row = self._nav.currentRow()
        if 0 <= row < len(self._category_titles):
            return self._category_titles[row]
        return ""

    def _reset_current_page(self) -> None:
        title = self._current_title()
        prefixes = PAGE_KEY_PREFIXES.get(title, ())
        if not prefixes:
            QMessageBox.information(self, "Restore This Page", "This page has nothing to restore.")
            return
        self._staged.revert()
        changed = self._reset_keys(tuple(prefixes))
        QMessageBox.information(
            self,
            "Restore This Page",
            f"Restored {changed} setting(s) on {title}. Reopen Settings to see every value refreshed.",
        )

    def _reset_all_settings(self) -> None:
        ans = QMessageBox.question(
            self, "Restore Everything", "Reset every NookFM setting to its default?"
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._staged.revert()
        self._core.config.reset_to_defaults()
        QMessageBox.information(self, "Restore Everything", "All settings are back to their defaults.")

    def _add_page(self, title: str, widget: QWidget) -> None:
        cat_idx = len(self._scroll_pages)
        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(14, 12, 14, 12)
        host_lay.setSpacing(10)

        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        host_lay.addWidget(heading)
        description = PAGE_DESCRIPTIONS.get(title)
        if description:
            sub = QLabel(description)
            sub.setObjectName("MutedLabel")
            sub.setWordWrap(True)
            host_lay.addWidget(sub)
        host_lay.addWidget(widget, 1)
        self._page_hosts[cat_idx] = (host_lay, widget)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(host)
        self._scroll_pages.append(scroll)
        self._category_titles.append(title)
        self._nav.addItem(title)
        self._stack.addWidget(scroll)

        # Index all settings controls inside this page
        self._index_page_widgets(cat_idx, title, widget)

    def select_page(self, title: str) -> bool:
        """Jump to a page by its title, so other surfaces can deep-link into Settings."""
        wanted = (title or "").strip().lower()
        for index, name in enumerate(self._category_titles):
            if name.strip().lower() == wanted:
                self._nav.setCurrentRow(index)
                return True
        for index, name in enumerate(self._category_titles):
            if wanted and wanted in name.strip().lower():
                self._nav.setCurrentRow(index)
                return True
        return False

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

    def _confirm_close(self) -> bool:
        """Ask what to do with pending changes. False means keep the window open."""
        if not self._staged.pending_count() or self._staged.instant:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Unsaved settings")
        box.setText(f"{self._staged.pending_count()} change(s) have not been applied.")
        btn_apply = box.addButton("Apply", QMessageBox.ButtonRole.AcceptRole)
        btn_discard = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Keep Editing", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_apply:
            self._staged.apply()
            return True
        if clicked is btn_discard:
            self._staged.revert()
            return True
        return False

    def done(self, result: int) -> None:
        if not self._confirm_close():
            return
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)

    def closeEvent(self, event) -> None:
        if not self._confirm_close():
            event.ignore()
            return
        mark_destroyed(self)
        clear_focus_safely(self)
        super().closeEvent(event)
