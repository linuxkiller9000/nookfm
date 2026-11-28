"""The shortcuts manager: a list of actions beside a physical keyboard that lights up."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWidgets import QKeySequenceEdit

from nookfm.core.application import NookCoreApp
from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.ui.keyboard_map import KeyboardMap, covered_keys, describe_sequence, find_conflicts, keys_from_sequence
from nookfm.ui.shortcuts import resolve_shortcuts


class ShortcutManagerDialog(QDialog):
    """Search, rebind, spot conflicts and see the binding on a real keyboard."""

    def __init__(self, core: NookCoreApp, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._core = core
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(880, 600)

        saved = dict(self._core.config.get("shortcuts", {}) or {})
        self._bindings: dict[str, str] = {}
        for entry in resolve_shortcuts(saved):
            self._bindings[entry.action_id] = entry.sequence
        self._labels: dict[str, tuple[str, str]] = {}
        for entry in resolve_shortcuts(saved):
            self._labels[entry.action_id] = (entry.category, entry.label)
        self._current: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        title = QLabel("Keyboard shortcuts")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        subtitle = QLabel("Pick an action, press the keys you want, and the map shows them on the keyboard.")
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search actions")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._refresh_list)
        self.category = QComboBox()
        self.category.addItem("Every category", "")
        for name in sorted({cat for cat, _ in self._labels.values()}):
            self.category.addItem(name, name)
        self.category.currentIndexChanged.connect(self._refresh_list)
        top.addWidget(self.search, 1)
        top.addWidget(self.category)
        root.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.setObjectName("ShortcutList")
        self.list.currentItemChanged.connect(lambda *_: self._load_selected())
        split.addWidget(self.list)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        self.keyboard = KeyboardMap()
        right_lay.addWidget(self.keyboard, 1)

        self.action_lbl = QLabel("Select an action")
        self.action_lbl.setObjectName("PageTitle")
        self.action_lbl.setWordWrap(True)
        right_lay.addWidget(self.action_lbl)
        self.description_lbl = QLabel("")
        self.description_lbl.setObjectName("MutedLabel")
        self.description_lbl.setWordWrap(True)
        right_lay.addWidget(self.description_lbl)

        row = QHBoxLayout()
        self.editor = QKeySequenceEdit()
        self.editor.setObjectName("ShortcutEditor")
        self.editor.setToolTip("Click here, then press the keys you want")
        self.editor.editingFinished.connect(self._apply_editor)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self._clear_binding)
        self.reset_btn = QPushButton("Reset This Action")
        self.reset_btn.clicked.connect(self._reset_current)
        row.addWidget(self.editor, 1)
        row.addWidget(self.clear_btn)
        row.addWidget(self.reset_btn)
        right_lay.addLayout(row)

        self.conflict_lbl = QLabel("")
        self.conflict_lbl.setObjectName("MutedLabel")
        self.conflict_lbl.setWordWrap(True)
        right_lay.addWidget(self.conflict_lbl)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)

        bottom = QHBoxLayout()
        self.reset_all_btn = QPushButton("Reset All to Defaults")
        self.reset_all_btn.clicked.connect(self._reset_all)
        self.overview_btn = QPushButton("Show Every Binding")
        self.overview_btn.setCheckable(True)
        self.overview_btn.toggled.connect(self._refresh_keyboard)
        bottom.addWidget(self.reset_all_btn)
        bottom.addWidget(self.overview_btn)
        bottom.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save_and_close)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        root.addLayout(bottom)

        self._refresh_list()
        if self.list.count():
            self._load_selected()
        else:
            self._set_editor_enabled(False)

    # ---- list ------------------------------------------------------
    def _refresh_list(self, *_args) -> None:
        query = self.search.text().strip().lower()
        wanted_category = str(self.category.currentData() or "")
        keep = self._current
        self.list.blockSignals(True)
        self.list.clear()
        for action_id, (category, label) in sorted(self._labels.items(), key=lambda kv: (kv[1][0], kv[1][1])):
            if wanted_category and category != wanted_category:
                continue
            sequence = self._bindings.get(action_id, "")
            haystack = f"{label} {category} {sequence}".lower()
            if query and query not in haystack:
                continue
            item = QListWidgetItem(f"{label}    {describe_sequence(sequence) or 'unassigned'}")
            item.setData(Qt.ItemDataRole.UserRole, action_id)
            self.list.addItem(item)
        self.list.blockSignals(False)
        for row in range(self.list.count()):
            if self.list.item(row).data(Qt.ItemDataRole.UserRole) == keep:
                self.list.setCurrentRow(row)
                break
        else:
            if self.list.count():
                self.list.setCurrentRow(0)

    def _selected_id(self) -> str:
        item = self.list.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else ""

    def _set_editor_enabled(self, enabled: bool) -> None:
        for widget in (self.editor, self.clear_btn, self.reset_btn):
            widget.setEnabled(enabled)

    def _load_selected(self) -> None:
        action_id = self._selected_id()
        self._current = action_id
        if not action_id:
            self._set_editor_enabled(False)
            return
        self._set_editor_enabled(True)
        category, label = self._labels.get(action_id, ("", action_id))
        self.action_lbl.setText(label)
        self.description_lbl.setText(f"{category} · {self._bindings.get(action_id, '') or 'unassigned'}")
        sequence = self._bindings.get(action_id, "")
        self.editor.setKeySequence(QKeySequence(sequence))
        self._refresh_keyboard()

    def _refresh_keyboard(self) -> None:
        if self.overview_btn.isChecked():
            keys = covered_keys([s for s in self._bindings.values() if s])
            self.conflict_lbl.setText("Showing every key that is in use.")
        else:
            keys = keys_from_sequence(self._bindings.get(self._current, ""))
            self.conflict_lbl.setText(self._conflict_text(self._current))
        self.keyboard.set_active_keys(keys)

    # ---- editing ---------------------------------------------------
    def _conflict_text(self, action_id: str) -> str:
        sequence = self._bindings.get(action_id, "")
        if not sequence:
            return "Unassigned. Click the box and press keys to set one."
        conflicts = find_conflicts(self._bindings)
        key = "+".join(sorted(keys_from_sequence(sequence)))
        others = [a for a in conflicts.get(key, []) if a != action_id]
        if not others:
            return f"{describe_sequence(sequence)} · no conflict"
        names = ", ".join(self._labels.get(a, ("", a))[1] for a in others)
        return f"{describe_sequence(sequence)} is also used by {names}. Only one of them will fire."

    def _apply_editor(self) -> None:
        action_id = self._current
        if not action_id:
            return
        sequence = self.editor.keySequence().toString()
        self._bindings[action_id] = sequence
        self.description_lbl.setText(
            f"{self._labels.get(action_id, ('', ''))[0]} · {sequence or 'unassigned'}"
        )
        self._refresh_list()
        self._refresh_keyboard()

    def _clear_binding(self) -> None:
        if not self._current:
            return
        self.editor.setKeySequence(QKeySequence())
        self._apply_editor()

    def _reset_current(self) -> None:
        action_id = self._current
        if not action_id:
            return
        self._bindings[action_id] = str(DEFAULT_SHORTCUTS.get(action_id, ""))
        self.editor.setKeySequence(QKeySequence(self._bindings[action_id]))
        self._refresh_list()
        self._refresh_keyboard()

    def _reset_all(self) -> None:
        for action_id in list(self._bindings):
            self._bindings[action_id] = str(DEFAULT_SHORTCUTS.get(action_id, ""))
        self._refresh_list()
        self._load_selected()
        self._refresh_keyboard()

    # ---- saving ----------------------------------------------------
    def bindings(self) -> dict[str, str]:
        return dict(self._bindings)

    def _save_and_close(self) -> None:
        current = dict(self._core.config.get("shortcuts", {}) or {})
        for action_id, sequence in self._bindings.items():
            default = str(DEFAULT_SHORTCUTS.get(action_id, ""))
            if sequence == default:
                current.pop(action_id, None)
            else:
                current[action_id] = sequence
        self._core.config.set("shortcuts", current)
        self.accept()

    def conflicts(self) -> dict[str, list[str]]:
        return find_conflicts(self._bindings)
