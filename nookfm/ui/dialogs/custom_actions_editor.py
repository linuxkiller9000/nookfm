"""Editor for user-defined context-menu actions.

One list on the left, a form on the right, so an action can be written, checked
and reordered without a chain of dialogs.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.custom_actions import PLACEHOLDERS, TARGET_LABELS, CustomAction, load_actions, save_actions


class CustomActionsEditor(QDialog):
    """Add, edit, reorder and test custom actions; saves on OK."""

    def __init__(self, core, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._actions: list[CustomAction] = load_actions(core.config)
        self._index = -1
        self.setWindowTitle("Custom Actions")
        self.resize(760, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        title = QLabel("Custom actions")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        subtitle = QLabel("Right-click entries in the file list. Placeholders: " + PLACEHOLDERS)
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        body = QHBoxLayout()
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setObjectName("CustomActionList")
        self.list.currentRowChanged.connect(self._load_row)
        left.addWidget(self.list, 1)

        btn_row = QHBoxLayout()
        for label, slot in (
            ("Add", self._add),
            ("Duplicate", self._duplicate),
            ("Remove", self._remove),
            ("Up", lambda: self._move(-1)),
            ("Down", lambda: self._move(1)),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            btn_row.addWidget(btn)
        left.addLayout(btn_row)
        body.addLayout(left, 1)

        form_box = QWidget()
        form = QFormLayout(form_box)
        self.name_edit = QLineEdit()
        self.command_edit = QLineEdit()
        self.command_edit.setPlaceholderText("e.g. ffmpeg -i %f %n.mp4")
        self.ext_edit = QLineEdit()
        self.ext_edit.setPlaceholderText("png, jpg (empty means every type)")
        self.target_combo = QComboBox()
        for key, label in TARGET_LABELS.items():
            self.target_combo.addItem(label, key)
        self.multiple_box = QCheckBox("Allow more than one selected item")
        self.terminal_box = QCheckBox("Run in a terminal window")
        self.confirm_box = QCheckBox("Ask before running")
        self.workdir_edit = QLineEdit()
        self.workdir_edit.setPlaceholderText("Empty means the current folder")

        form.addRow("Name:", self.name_edit)
        form.addRow("Command:", self.command_edit)
        form.addRow("File types:", self.ext_edit)
        form.addRow("Applies to:", self.target_combo)
        form.addRow("", self.multiple_box)
        form.addRow("", self.terminal_box)
        form.addRow("", self.confirm_box)
        form.addRow("Working folder:", self.workdir_edit)
        body.addWidget(form_box, 1)
        root.addLayout(body, 1)

        bottom = QHBoxLayout()
        self.test_btn = QPushButton("Test with selection")
        self.test_btn.setToolTip("Runs the action on the files currently selected in the window")
        self.test_btn.clicked.connect(self._test)
        bottom.addWidget(self.test_btn)
        bottom.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save_and_close)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        root.addLayout(bottom)

        self._refresh_list()
        if self._actions:
            self.list.setCurrentRow(0)
            self._load_row(0)
        else:
            self._set_form_enabled(False)

    # ---- list ------------------------------------------------------
    def _refresh_list(self, select: int | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for action in self._actions:
            item = QListWidgetItem(action.name)
            item.setToolTip(action.command)
            self.list.addItem(item)
        self.list.blockSignals(False)
        if select is not None and 0 <= select < len(self._actions):
            self.list.setCurrentRow(select)
            self._load_row(select)

    def _set_form_enabled(self, enabled: bool) -> None:
        for widget in (self.name_edit, self.command_edit, self.ext_edit, self.target_combo,
                       self.multiple_box, self.terminal_box, self.confirm_box, self.workdir_edit, self.test_btn):
            widget.setEnabled(enabled)

    def _load_row(self, row: int) -> None:
        self._index = row
        if not (0 <= row < len(self._actions)):
            self._set_form_enabled(False)
            return
        self._set_form_enabled(True)
        action = self._actions[row]
        self.name_edit.setText(action.name)
        self.command_edit.setText(action.command)
        self.ext_edit.setText(", ".join(action.extensions))
        idx = self.target_combo.findData(action.target)
        self.target_combo.setCurrentIndex(max(0, idx))
        self.multiple_box.setChecked(action.multiple)
        self.terminal_box.setChecked(action.run_in_terminal)
        self.confirm_box.setChecked(action.confirm)
        self.workdir_edit.setText(action.working_dir)

    def _commit_form(self) -> None:
        """Write the form back into the current action before moving away from it."""
        if not (0 <= self._index < len(self._actions)):
            return
        action = self._actions[self._index]
        action.name = self.name_edit.text().strip() or action.name
        action.command = self.command_edit.text().strip() or action.command
        action.extensions = [
            part.strip().lower().lstrip(".")
            for part in self.ext_edit.text().replace(";", ",").split(",")
            if part.strip()
        ]
        action.target = str(self.target_combo.currentData() or "any")
        action.multiple = self.multiple_box.isChecked()
        action.run_in_terminal = self.terminal_box.isChecked()
        action.confirm = self.confirm_box.isChecked()
        action.working_dir = self.workdir_edit.text().strip()

    # ---- buttons ---------------------------------------------------
    def _add(self) -> None:
        self._commit_form()
        self._actions.append(CustomAction(name="New action", command=""))
        self._refresh_list(select=len(self._actions) - 1)
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _duplicate(self) -> None:
        self._commit_form()
        if not (0 <= self._index < len(self._actions)):
            return
        source = self._actions[self._index]
        clone = CustomAction(
            name=f"{source.name} copy",
            command=source.command,
            extensions=list(source.extensions),
            multiple=source.multiple,
            target=source.target,
            run_in_terminal=source.run_in_terminal,
            confirm=source.confirm,
            working_dir=source.working_dir,
        )
        self._actions.insert(self._index + 1, clone)
        self._refresh_list(select=self._index + 1)

    def _remove(self) -> None:
        if not (0 <= self._index < len(self._actions)):
            return
        del self._actions[self._index]
        self._refresh_list(select=min(self._index, len(self._actions) - 1))

    def _move(self, delta: int) -> None:
        self._commit_form()
        row = self._index
        target = row + delta
        if not (0 <= row < len(self._actions)) or not (0 <= target < len(self._actions)):
            return
        self._actions[row], self._actions[target] = self._actions[target], self._actions[row]
        self._refresh_list(select=target)

    def _test(self) -> None:
        self._commit_form()
        if not (0 <= self._index < len(self._actions)):
            return
        from nookfm.core.custom_actions import run_action

        action = self._actions[self._index]
        if not action.command.strip():
            QMessageBox.information(self, "Test action", "Write a command first.")
            return
        entries = []
        window = self.parent()
        if window is not None and hasattr(window, "file_area"):
            entries = window.file_area().selected_entries()
        directory = getattr(window, "current_dir", lambda: Path.home())() if window is not None else Path.home()
        if not entries:
            QMessageBox.information(self, "Test action", "Select a file in the window first, then test.")
            return
        try:
            run_action(action, [e.path for e in entries], directory)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            QMessageBox.warning(self, "Test action", f"Could not run it: {exc}")

    def _save_and_close(self) -> None:
        self._commit_form()
        cleaned = [a for a in self._actions if a.name.strip() and a.command.strip()]
        save_actions(self._core.config, cleaned)
        self._actions = cleaned
        self.accept()

    def actions(self) -> list[CustomAction]:
        return list(self._actions)
