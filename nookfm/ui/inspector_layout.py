"""Right panel layout: which sections show and in what order, and the quick-action buttons.

Everything is a plain setting (keys under `inspector.`), so layouts, design presets and
Settings all edit the same values. This module holds the data model and the editor
dialog; `InspectorSidebar` builds its widgets from it.
"""

from __future__ import annotations

import copy
import uuid
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

SECTIONS: tuple[tuple[str, str], ...] = (
    ("preview", "Preview"),
    ("title", "Name and type"),
    ("actions", "Actions"),
    ("details", "Details"),
    ("extra", "Hashes and notes"),
)
SECTION_IDS = tuple(sid for sid, _label in SECTIONS)

CORE_ACTIONS: tuple[tuple[str, str], ...] = (
    ("open", "Open"),
    ("copy", "Copy"),
    ("cut", "Cut"),
    ("delete", "Delete"),
    ("convert", "Convert"),
    ("hashes", "Hashes"),
    ("props", "Props"),
)
EXTRA_ACTIONS: tuple[tuple[str, str], ...] = (
    ("rename", "Rename"),
    ("duplicate", "Duplicate"),
    ("compress_zip", "Zip"),
    ("extract_here", "Extract"),
    ("batch", "Batch"),
    ("terminal", "Terminal"),
    ("copy_path", "Copy Path"),
    ("perm_delete", "Shred"),
)
CORE_IDS = {aid for aid, _l in CORE_ACTIONS}
LABELS = dict(CORE_ACTIONS) | dict(EXTRA_ACTIONS)

KEY_ORDER = "inspector.section_order"
KEY_HIDDEN = "inspector.hidden_sections"
KEY_PREVIEW_H = "inspector.preview_height"
KEY_COLUMNS = "inspector.action_columns"
KEY_ACTIONS = "inspector.actions"
KEY_PLUS = "inspector.show_add_button"

DEFAULT_PREVIEW_H = 240
LAYOUT_DEFAULTS: tuple[tuple[str, Any], ...] = (
    (KEY_ORDER, []),
    (KEY_HIDDEN, []),
    (KEY_PREVIEW_H, DEFAULT_PREVIEW_H),
    (KEY_COLUMNS, 3),
    (KEY_ACTIONS, None),
    (KEY_PLUS, True),
)


def soft_wrap(text: str, chunk: int = 18) -> str:
    """Add invisible break points so long unspaced names and paths wrap instead of clipping."""
    out: list[str] = []
    run = 0
    for ch in str(text):
        out.append(ch)
        run = 0 if ch.isspace() else run + 1
        if ch in "/_-.,:;=&?" or run >= chunk:
            out.append("\u200b")
            run = 0 if ch in "/_-.,:;=&?" else 0
    return "".join(out)


def section_order(config: Any) -> list[str]:
    raw = config.get(KEY_ORDER, []) or []
    order = [str(s) for s in raw if str(s) in SECTION_IDS] if isinstance(raw, (list, tuple)) else []
    seen: list[str] = []
    for sid in order:
        if sid not in seen:
            seen.append(sid)
    for sid in SECTION_IDS:  # sections missing from a saved order keep their default place
        if sid not in seen:
            seen.append(sid)
    return seen


def hidden_sections(config: Any) -> set[str]:
    raw = config.get(KEY_HIDDEN, []) or []
    return {str(s) for s in raw if str(s) in SECTION_IDS} if isinstance(raw, (list, tuple)) else set()


def default_actions() -> list[dict[str, Any]]:
    return [{"id": f"core_{aid}", "kind": "core", "action": aid, "label": label} for aid, label in CORE_ACTIONS]


def _clean(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    kind = str(item.get("kind", "builtin") or "builtin")
    if kind not in ("core", "builtin", "command", "custom"):
        return None
    action = str(item.get("action", "") or "")
    label = str(item.get("label", "") or LABELS.get(action, "") or action or "Action")
    if kind == "core" and action not in CORE_IDS:
        return None
    if kind == "custom" and not str(item.get("name", "") or action):
        return None
    clean = dict(item)
    clean.update({"kind": kind, "action": action, "label": label})
    clean["id"] = str(item.get("id") or f"act_{uuid.uuid4().hex[:8]}")
    return clean


def load_actions(config: Any) -> list[dict[str, Any]]:
    """The panel's buttons in order. Until the user edits them: the seven core actions plus any
    shortcuts they pinned with the old '+' button."""
    raw = config.get(KEY_ACTIONS, None)
    if isinstance(raw, list):
        return [c for c in (_clean(i) for i in raw) if c is not None]
    items = default_actions()
    legacy = config.get("sidebars.overview_shortcuts", []) or []
    if isinstance(legacy, list):
        items += [c for c in (_clean(i) for i in legacy) if c is not None and c["kind"] in ("builtin", "command")]
    return items


def save_actions(config: Any, items: list[dict[str, Any]]) -> None:
    config.set(KEY_ACTIONS, copy.deepcopy(items))


class InspectorLayoutDialog(QDialog):
    """Edit the right panel: sections (show, hide, order, preview height) and action buttons."""

    def __init__(self, config: Any, custom_action_names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._custom_names = list(custom_action_names)
        self.setWindowTitle("Customize right panel")
        self.resize(460, 520)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # ---- sections ----
        sec = QWidget()
        sl = QVBoxLayout(sec)
        sl.addWidget(QLabel("Tick what the Overview tab shows. Drag to reorder."))
        self.section_list = QListWidget()
        self.section_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.section_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        hidden = hidden_sections(config)
        labels = dict(SECTIONS)
        for sid in section_order(config):
            item = QListWidgetItem(labels[sid])
            item.setData(Qt.ItemDataRole.UserRole, sid)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
            item.setCheckState(Qt.CheckState.Unchecked if sid in hidden else Qt.CheckState.Checked)
            self.section_list.addItem(item)
        sl.addWidget(self.section_list, 1)
        form = QFormLayout()
        self.spin_h = QSpinBox()
        self.spin_h.setRange(80, 900)
        self.spin_h.setSuffix(" px")
        self.spin_h.setValue(int(config.get(KEY_PREVIEW_H, DEFAULT_PREVIEW_H) or DEFAULT_PREVIEW_H))
        form.addRow("Tallest preview:", self.spin_h)
        self.spin_cols = QSpinBox()
        self.spin_cols.setRange(1, 6)
        self.spin_cols.setValue(int(config.get(KEY_COLUMNS, 3) or 3))
        form.addRow("Action columns (at most):", self.spin_cols)
        self.cb_plus = QCheckBox("Show the + button that opens this editor")
        self.cb_plus.setChecked(bool(config.get(KEY_PLUS, True)))
        form.addRow("", self.cb_plus)
        sl.addLayout(form)
        tabs.addTab(sec, "Sections")

        # ---- actions ----
        act = QWidget()
        al = QVBoxLayout(act)
        al.addWidget(QLabel("Buttons shown under the preview. Drag to reorder."))
        self.action_list = QListWidget()
        self.action_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.action_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        for it in load_actions(config):
            self._add_item(it)
        al.addWidget(self.action_list, 1)
        row = QHBoxLayout()
        self.add_combo = QComboBox()
        self._fill_add_combo()
        btn_add = QPushButton("Add")
        btn_add.clicked.connect(self._add_from_combo)
        row.addWidget(self.add_combo, 1)
        row.addWidget(btn_add)
        al.addLayout(row)
        cmd = QHBoxLayout()
        self.cmd_label = QLineEdit()
        self.cmd_label.setPlaceholderText("Label")
        self.cmd_cmd = QLineEdit()
        self.cmd_cmd.setPlaceholderText("Command, e.g. code {file}")
        btn_cmd = QPushButton("Add command")
        btn_cmd.clicked.connect(self._add_command)
        cmd.addWidget(self.cmd_label, 1)
        cmd.addWidget(self.cmd_cmd, 2)
        cmd.addWidget(btn_cmd)
        al.addLayout(cmd)
        tools = QHBoxLayout()
        btn_rm = QPushButton("Remove selected")
        btn_rm.clicked.connect(self._remove_selected)
        btn_reset = QPushButton("Reset to defaults")
        btn_reset.clicked.connect(self._reset_actions)
        tools.addWidget(btn_rm)
        tools.addWidget(btn_reset)
        tools.addStretch(1)
        al.addLayout(tools)
        tabs.addTab(act, "Actions")

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._save_and_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    # ---- helpers ----
    def _fill_add_combo(self) -> None:
        self.add_combo.clear()
        for aid, label in CORE_ACTIONS:
            self.add_combo.addItem(f"{label}", ("core", aid, label))
        for aid, label in EXTRA_ACTIONS:
            self.add_combo.addItem(f"{label}", ("builtin", aid, label))
        for name in self._custom_names:
            self.add_combo.addItem(f"Custom action: {name}", ("custom", name, name))

    def _add_item(self, it: dict[str, Any]) -> None:
        item = QListWidgetItem(str(it.get("label", "Action")))
        kind = it.get("kind")
        tag = {"core": "", "builtin": "", "command": "  (command)", "custom": "  (custom action)"}.get(str(kind), "")
        item.setText(f"{it.get('label', 'Action')}{tag}")
        item.setData(Qt.ItemDataRole.UserRole, copy.deepcopy(it))
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled)
        self.action_list.addItem(item)

    def _add_from_combo(self) -> None:
        data = self.add_combo.currentData()
        if not data:
            return
        kind, action, label = data
        entry: dict[str, Any] = {"id": f"act_{uuid.uuid4().hex[:8]}", "kind": kind, "action": action, "label": label}
        if kind == "custom":
            entry["name"] = action
        self._add_item(entry)

    def _add_command(self) -> None:
        cmd = self.cmd_cmd.text().strip()
        if not cmd:
            return
        label = self.cmd_label.text().strip() or cmd.split()[0][:14]
        self._add_item(
            {"id": f"act_{uuid.uuid4().hex[:8]}", "kind": "command", "action": "command", "label": label,
             "command": cmd, "run_in_terminal": False}
        )
        self.cmd_label.clear()
        self.cmd_cmd.clear()

    def _remove_selected(self) -> None:
        for item in self.action_list.selectedItems():
            self.action_list.takeItem(self.action_list.row(item))

    def _reset_actions(self) -> None:
        self.action_list.clear()
        for it in default_actions():
            self._add_item(it)

    def collect_actions(self) -> list[dict[str, Any]]:
        return [self.action_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.action_list.count())]

    def collect_sections(self) -> tuple[list[str], list[str]]:
        order, hidden = [], []
        for i in range(self.section_list.count()):
            item = self.section_list.item(i)
            sid = str(item.data(Qt.ItemDataRole.UserRole))
            order.append(sid)
            if item.checkState() != Qt.CheckState.Checked:
                hidden.append(sid)
        return order, hidden

    def _save_and_accept(self) -> None:
        order, hidden = self.collect_sections()
        batch = getattr(self._config, "batch", None)
        ctx = batch() if callable(batch) else None
        if ctx is not None:
            ctx.__enter__()
        try:
            self._config.set(KEY_ORDER, order, save=False)
            self._config.set(KEY_HIDDEN, hidden, save=False)
            self._config.set(KEY_PREVIEW_H, int(self.spin_h.value()), save=False)
            self._config.set(KEY_COLUMNS, int(self.spin_cols.value()), save=False)
            self._config.set(KEY_PLUS, bool(self.cb_plus.isChecked()), save=False)
            self._config.set(KEY_ACTIONS, self.collect_actions())
        finally:
            if ctx is not None:
                ctx.__exit__(None, None, None)
        self.accept()
