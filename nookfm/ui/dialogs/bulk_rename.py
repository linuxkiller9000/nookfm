"""Thunar-style bulk rename: pick a mode, see old -> new, press Rename."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.core.undo import RenameAction
from nookfm.filesystem.browser import FileEntry
from nookfm.ui.qt_safety import clear_focus_safely, mark_destroyed

CLASH_COLOR = "#f87171"
MODE_LABELS = [
    ("Name only", "name"),
    ("Suffix", "suffix"),
    ("Search and Replace", "replace"),
    ("Insert", "insert"),
    ("Numbering", "number"),
    ("Date", "date"),
    ("Uppercase / Lowercase", "case"),
]


class BulkRenameDialog(QDialog):
    """Small, focused rename dialog with a live old-to-new list."""

    def __init__(self, core: NookCoreApp, entries: list[FileEntry], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._entries = list(entries)
        self.setWindowTitle(f"Rename {len(self._entries)} items" if len(self._entries) > 1 else "Rename")
        self.resize(680, 480)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        for label, key in MODE_LABELS:
            self.mode_combo.addItem(label, key)
        mode_row.addWidget(self.mode_combo, 1)
        lay.addLayout(mode_row)

        self.fields = QStackedWidget()
        lay.addWidget(self.fields)

        # Name only
        w_name = QWidget()
        f_name = QHBoxLayout(w_name)
        f_name.setContentsMargins(0, 0, 0, 0)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("New name for the selection (numbers are added when there are several)")
        f_name.addWidget(QLabel("Name:"))
        f_name.addWidget(self.name_edit, 1)
        self.fields.addWidget(w_name)

        # Suffix
        w_suffix = QWidget()
        f_suffix = QHBoxLayout(w_suffix)
        f_suffix.setContentsMargins(0, 0, 0, 0)
        self.suffix_edit = QLineEdit()
        self.suffix_edit.setPlaceholderText("Text added before the extension, e.g. _final")
        f_suffix.addWidget(QLabel("Suffix:"))
        f_suffix.addWidget(self.suffix_edit, 1)
        self.fields.addWidget(w_suffix)

        # Search and replace
        w_replace = QWidget()
        f_replace = QHBoxLayout(w_replace)
        f_replace.setContentsMargins(0, 0, 0, 0)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find")
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with")
        f_replace.addWidget(QLabel("Find:"))
        f_replace.addWidget(self.find_edit, 1)
        f_replace.addWidget(QLabel("Replace:"))
        f_replace.addWidget(self.replace_edit, 1)
        self.fields.addWidget(w_replace)

        # Insert
        w_insert = QWidget()
        f_insert = QHBoxLayout(w_insert)
        f_insert.setContentsMargins(0, 0, 0, 0)
        self.insert_edit = QLineEdit()
        self.insert_edit.setPlaceholderText("Text to insert")
        self.insert_pos = QComboBox()
        self.insert_pos.addItem("At the start", "start")
        self.insert_pos.addItem("At the end", "end")
        self.insert_pos.addItem("After character...", "at")
        self.insert_at = QSpinBox()
        self.insert_at.setRange(0, 200)
        self.insert_at.setValue(0)
        f_insert.addWidget(QLabel("Text:"))
        f_insert.addWidget(self.insert_edit, 1)
        f_insert.addWidget(self.insert_pos)
        f_insert.addWidget(self.insert_at)
        self.fields.addWidget(w_insert)

        # Numbering
        w_number = QWidget()
        f_number = QHBoxLayout(w_number)
        f_number.setContentsMargins(0, 0, 0, 0)
        self.number_base = QLineEdit()
        self.number_base.setPlaceholderText("Base name (optional)")
        self.number_start = QSpinBox()
        self.number_start.setRange(0, 99999)
        self.number_start.setValue(1)
        self.number_pad = QSpinBox()
        self.number_pad.setRange(1, 8)
        self.number_pad.setValue(2)
        f_number.addWidget(QLabel("Base:"))
        f_number.addWidget(self.number_base, 1)
        f_number.addWidget(QLabel("Start:"))
        f_number.addWidget(self.number_start)
        f_number.addWidget(QLabel("Digits:"))
        f_number.addWidget(self.number_pad)
        self.fields.addWidget(w_number)

        # Date
        w_date = QWidget()
        f_date = QHBoxLayout(w_date)
        f_date.setContentsMargins(0, 0, 0, 0)
        self.date_format = QLineEdit("%Y-%m-%d")
        self.date_pos = QComboBox()
        self.date_pos.addItem("Prefix", "prefix")
        self.date_pos.addItem("Suffix", "suffix")
        f_date.addWidget(QLabel("Format:"))
        f_date.addWidget(self.date_format, 1)
        f_date.addWidget(self.date_pos)
        self.fields.addWidget(w_date)

        # Case
        w_case = QWidget()
        f_case = QHBoxLayout(w_case)
        f_case.setContentsMargins(0, 0, 0, 0)
        self.case_combo = QComboBox()
        self.case_combo.addItem("lowercase", "lower")
        self.case_combo.addItem("UPPERCASE", "upper")
        self.case_combo.addItem("Title Case", "title")
        f_case.addWidget(QLabel("Change to:"))
        f_case.addWidget(self.case_combo, 1)
        self.fields.addWidget(w_case)

        self.preview = QTableWidget(0, 3)
        self.preview.setHorizontalHeaderLabels(["Current name", "New name", "Status"])
        self.preview.verticalHeader().setVisible(False)
        self.preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview.horizontalHeader().setStretchLastSection(False)
        self.preview.horizontalHeader().setSectionResizeMode(0, self.preview.horizontalHeader().ResizeMode.Stretch)
        self.preview.horizontalHeader().setSectionResizeMode(1, self.preview.horizontalHeader().ResizeMode.Stretch)
        self.preview.horizontalHeader().setSectionResizeMode(2, self.preview.horizontalHeader().ResizeMode.ResizeToContents)
        lay.addWidget(self.preview, 1)

        self.summary = QLabel("")
        self.summary.setObjectName("MutedLabel")
        lay.addWidget(self.summary)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.rename_btn = QPushButton("Rename")
        self.rename_btn.setObjectName("PrimaryButton")
        self.rename_btn.clicked.connect(self._apply)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("GhostButton")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        footer.addWidget(self.rename_btn)
        lay.addLayout(footer)

        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        for widget in (self.name_edit, self.suffix_edit, self.find_edit, self.replace_edit, self.insert_edit, self.number_base, self.date_format):
            widget.textChanged.connect(self._refresh)
        for combo in (self.insert_pos, self.date_pos, self.case_combo):
            combo.currentIndexChanged.connect(self._refresh)
        for spin in (self.number_start, self.number_pad, self.insert_at):
            spin.valueChanged.connect(self._refresh)

        self._on_mode_changed()

    # --- naming ---------------------------------------------------------
    def _mode(self) -> str:
        return str(self.mode_combo.currentData())

    def _on_mode_changed(self) -> None:
        self.fields.setCurrentIndex(self.mode_combo.currentIndex())
        self._refresh()

    def new_name_for(self, entry: FileEntry, index: int) -> str:
        mode = self._mode()
        path = entry.path
        stem, suffix = path.stem, path.suffix
        if entry.is_dir:
            stem, suffix = path.name, ""
        if mode == "name":
            base = self.name_edit.text().strip()
            if not base:
                return entry.name
            return f"{base}{'' if len(self._entries) == 1 else f' {index + 1:02d}'}{suffix}"
        if mode == "suffix":
            text = self.suffix_edit.text()
            return f"{stem}{text}{suffix}" if text else entry.name
        if mode == "replace":
            find = self.find_edit.text()
            if not find:
                return entry.name
            return f"{stem.replace(find, self.replace_edit.text())}{suffix}"
        if mode == "insert":
            text = self.insert_edit.text()
            if not text:
                return entry.name
            where = str(self.insert_pos.currentData())
            if where == "start":
                return f"{text}{stem}{suffix}"
            if where == "end":
                return f"{stem}{text}{suffix}"
            pos = max(0, min(len(stem), self.insert_at.value()))
            return f"{stem[:pos]}{text}{stem[pos:]}{suffix}"
        if mode == "number":
            base = self.number_base.text().strip() or stem
            number = str(self.number_start.value() + index).zfill(self.number_pad.value())
            return f"{base} {number}{suffix}"
        if mode == "date":
            try:
                stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime(self.date_format.text() or "%Y-%m-%d")
            except (OSError, ValueError):
                stamp = datetime.now().strftime("%Y-%m-%d")
            if str(self.date_pos.currentData()) == "suffix":
                return f"{stem}_{stamp}{suffix}"
            return f"{stamp}_{stem}{suffix}"
        if mode == "case":
            kind = str(self.case_combo.currentData())
            if kind == "lower":
                new_stem = stem.lower()
            elif kind == "upper":
                new_stem = stem.upper()
            else:
                new_stem = re.sub(r"[A-Za-z]+", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), stem)
            return f"{new_stem}{suffix}"
        return entry.name

    def plan(self) -> list[tuple[FileEntry, str, str]]:
        """(entry, new_name, status) with status ready / unchanged / clash."""
        rows: list[tuple[FileEntry, str, str]] = []
        taken: set[str] = set()
        for index, entry in enumerate(self._entries):
            new_name = self.new_name_for(entry, index)
            status = "ready"
            if new_name == entry.name:
                status = "unchanged"
            elif new_name.lower() in taken:
                status = "clash"
            else:
                target = entry.path.with_name(new_name)
                if target.exists() and target != entry.path:
                    status = "clash"
            taken.add(new_name.lower())
            rows.append((entry, new_name, status))
        return rows

    def _refresh(self) -> None:
        rows = self.plan()
        self.preview.setRowCount(len(rows))
        for row, (entry, new_name, status) in enumerate(rows):
            self.preview.setItem(row, 0, QTableWidgetItem(entry.name))
            self.preview.setItem(row, 1, QTableWidgetItem(new_name))
            status_item = QTableWidgetItem(status)
            if status == "clash":
                status_item.setForeground(QColor(CLASH_COLOR))
                self.preview.item(row, 1).setForeground(QColor(CLASH_COLOR))
            self.preview.setItem(row, 2, status_item)
        ready = sum(1 for _, _, s in rows if s == "ready")
        clashes = sum(1 for _, _, s in rows if s == "clash")
        self.rename_btn.setEnabled(ready > 0)
        parts = [f"{ready} ready"]
        if clashes:
            parts.append(f"{clashes} clash")
        unchanged = len(rows) - ready - clashes
        if unchanged:
            parts.append(f"{unchanged} unchanged")
        self.summary.setText(" · ".join(parts))

    def _apply(self) -> None:
        renamed = 0
        errors: list[str] = []
        for entry, new_name, status in self.plan():
            if status != "ready":
                continue
            try:
                new_path = self._core.operations.rename(entry.path, new_name)
                self._core.undo.push(RenameAction(entry.path, new_path))
                renamed += 1
            except Exception as exc:  # noqa: BLE001 - reported to the user
                errors.append(f"{entry.name}: {exc}")
        self.renamed = renamed
        self.errors = errors
        self.accept()

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)
