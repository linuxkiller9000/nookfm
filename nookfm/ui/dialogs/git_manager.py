"""The Git manager: what changed, commit it, read history, switch branch."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from nookfm.git.repo_ops import (
    branches,
    commit as git_commit,
    commit_diff,
    create_branch,
    discard,
    has_upstream,
    log_entries,
    pull,
    push,
    remote_url,
    repo_root,
    stage,
    unstage,
)
from nookfm.git.status import FileStatus, git_available, read_status


class GitManagerDialog(QDialog):
    """One window for the repository the current folder sits in."""

    repository_changed = Signal(Path)

    def __init__(self, core, start_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._start = Path(start_path)
        self._root: Optional[Path] = repo_root(self._start)
        self.setWindowTitle("Git")
        self.resize(880, 640)

        lay = QVBoxLayout(self)
        self._header = QLabel("")
        self._header.setStyleSheet("font-weight:700; font-size:11pt;")
        lay.addWidget(self._header)
        self._sub = QLabel("")
        self._sub.setObjectName("SecondaryLabel")
        lay.addWidget(self._sub)

        top_row = QHBoxLayout()
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("GhostButton")
        self._refresh_btn.clicked.connect(self.refresh)
        self._repos_btn = QPushButton("Repositories")
        self._repos_btn.setObjectName("GhostButton")
        self._repos_btn.setToolTip("Every repository by name, and clone a new one (Ctrl+Shift+R)")
        self._repos_btn.clicked.connect(self.open_repo_list)
        self._pull_btn = QPushButton("Pull")
        self._pull_btn.setObjectName("GhostButton")
        self._pull_btn.setToolTip("git pull --ff-only")
        self._pull_btn.clicked.connect(self.do_pull)
        self._push_btn = QPushButton("Push")
        self._push_btn.setObjectName("GhostButton")
        self._push_btn.clicked.connect(self.do_push)
        top_row.addWidget(self._refresh_btn)
        top_row.addWidget(self._repos_btn)
        top_row.addStretch(1)
        top_row.addWidget(self._pull_btn)
        top_row.addWidget(self._push_btn)
        lay.addLayout(top_row)

        self._tabs = QTabWidget()
        lay.addWidget(self._tabs, 1)
        self._tabs.addTab(self._build_changes_tab(), "Changes")
        self._tabs.addTab(self._build_history_tab(), "History")
        self._tabs.addTab(self._build_branches_tab(), "Branches")

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setObjectName("GhostButton")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        lay.addLayout(close_row)

        self.refresh()

    # ---- tabs -------------------------------------------------------------
    def _build_changes_tab(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        self._changes = QListWidget()
        self._changes.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self._changes.itemChanged.connect(lambda _i: self._update_commit_state())
        lay.addWidget(self._changes, 1)

        row = QHBoxLayout()
        self._stage_btn = QPushButton("Stage selected")
        self._stage_btn.setObjectName("GhostButton")
        self._stage_btn.clicked.connect(self.do_stage)
        self._unstage_btn = QPushButton("Unstage selected")
        self._unstage_btn.setObjectName("GhostButton")
        self._unstage_btn.clicked.connect(self.do_unstage)
        self._discard_btn = QPushButton("Discard selected")
        self._discard_btn.setObjectName("GhostButton")
        self._discard_btn.clicked.connect(self.do_discard)
        self._diff_btn = QPushButton("Show diff")
        self._diff_btn.setObjectName("GhostButton")
        self._diff_btn.clicked.connect(self.show_selected_diff)
        row.addWidget(self._stage_btn)
        row.addWidget(self._unstage_btn)
        row.addWidget(self._discard_btn)
        row.addWidget(self._diff_btn)
        row.addStretch(1)
        lay.addLayout(row)

        self._message = QPlainTextEdit()
        self._message.setPlaceholderText("Commit message")
        self._message.setFixedHeight(78)
        self._message.textChanged.connect(self._update_commit_state)
        lay.addWidget(self._message)

        commit_row = QHBoxLayout()
        self._amend = QCheckBox("Amend the last commit")
        self._amend.toggled.connect(lambda _v: self._update_commit_state())
        self._push_after = QCheckBox("Push after commit")
        self._push_after.setChecked(bool(self._core.config.get("git.push_after_commit", False)))
        self._push_after.toggled.connect(
            lambda v: self._core.config.set("git.push_after_commit", bool(v))
        )
        self._commit_btn = QPushButton("Commit")
        self._commit_btn.setObjectName("PrimaryButton")
        self._commit_btn.clicked.connect(self.do_commit)
        commit_row.addWidget(self._amend)
        commit_row.addWidget(self._push_after)
        commit_row.addStretch(1)
        commit_row.addWidget(self._commit_btn)
        lay.addLayout(commit_row)

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("MutedLabel")
        self._status_lbl.setWordWrap(True)
        lay.addWidget(self._status_lbl)
        return page

    def _build_history_tab(self) -> QWidget:
        page = QWidget(self)
        lay = QHBoxLayout(page)
        self._history = QListWidget()
        self._history.currentItemChanged.connect(lambda *_: self.show_commit())
        lay.addWidget(self._history, 1)
        self._commit_view = QTextBrowser()
        self._commit_view.setMinimumWidth(360)
        lay.addWidget(self._commit_view, 1)
        return page

    def _build_branches_tab(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        self._branches = QListWidget()
        lay.addWidget(self._branches, 1)
        row = QHBoxLayout()
        self._switch_btn = QPushButton("Switch to selected")
        self._switch_btn.setObjectName("GhostButton")
        self._switch_btn.clicked.connect(self.do_switch_branch)
        self._new_branch = QLineEdit()
        self._new_branch.setPlaceholderText("New branch name")
        self._create_btn = QPushButton("Create and switch")
        self._create_btn.setObjectName("GhostButton")
        self._create_btn.clicked.connect(self.do_create_branch)
        row.addWidget(self._switch_btn)
        row.addStretch(1)
        row.addWidget(self._new_branch, 1)
        row.addWidget(self._create_btn)
        lay.addLayout(row)
        return page

    # ---- state ------------------------------------------------------------
    def open_repo_list(self) -> None:
        """Jump to the repository list, and follow it if another repo is opened."""
        from nookfm.ui.dialogs.repo_list import RepoListDialog

        start = self._root or self._start
        dialog = RepoListDialog(self._core, start, self)
        if dialog.exec() == dialog.DialogCode.Accepted and dialog.opened_path is not None:
            self._start = Path(dialog.opened_path)
            self.refresh()
            self.repository_changed.emit(self._start)

    def refresh(self) -> None:
        self._root = repo_root(self._start)
        if self._root is None:
            self._header.setText("Not a git repository")
            self._sub.setText(
                "This folder is not inside a repository. git is "
                + ("installed." if git_available() else "not installed, so nothing git can work.")
            )
            for widget in (self._changes, self._history, self._branches):
                widget.clear()
            self._commit_btn.setEnabled(False)
            return
        status = read_status(self._root)
        name = self._root.name
        remote = remote_url(self._root)
        self._header.setText(f"{name} · {status.branch or 'detached'}")
        bits = [status.summary()]
        if status.tracking_note:
            bits.append(status.tracking_note)
        if remote:
            bits.append(remote)
        elif not has_upstream(self._root):
            bits.append("no upstream set")
        self._sub.setText(" · ".join(b for b in bits if b))

        self._changes.blockSignals(True)
        self._changes.clear()
        for path, entry in sorted(status.files.items(), key=lambda kv: str(kv[0]).lower()):
            item = QListWidgetItem(self._row_text(self._root, path, entry))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            # Checked means "include in the next commit"; everything is included until you untick it.
            item.setCheckState(Qt.CheckState.Checked)
            self._changes.addItem(item)
        self._changes.blockSignals(False)

        limit = int(self._core.config.get("git.log_limit", 50) or 50)
        history = log_entries(self._root, limit=limit)
        self._history.clear()
        for commit in history.commits:
            item = QListWidgetItem(commit.line)
            item.setData(Qt.ItemDataRole.UserRole, commit.sha)
            item.setToolTip(f"{commit.author} · {commit.when}")
            self._history.addItem(item)
        if history.error:
            self._commit_view.setPlainText(history.error)

        self._branches.clear()
        for branch in branches(self._root):
            label = f"{branch.name}" + (" (current)" if branch.current else "")
            if branch.upstream:
                label += f"  →  {branch.upstream}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, branch.name)
            self._branches.addItem(item)
        self._update_commit_state()

    @staticmethod
    def _row_text(root: Path, path: Path, entry: FileStatus) -> str:
        try:
            rel = path.relative_to(root)
        except ValueError:
            rel = path
        where = "staged" if entry.staged else "working tree"
        return f"[{entry.code}] {rel}   ({entry.label}, {where})"

    def checked_paths(self) -> list[Path]:
        out: list[Path] = []
        for i in range(self._changes.count()):
            item = self._changes.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                out.append(Path(item.data(Qt.ItemDataRole.UserRole)))
        return out

    def selected_paths(self) -> list[Path]:
        return [Path(i.data(Qt.ItemDataRole.UserRole)) for i in self._changes.selectedItems()]

    def _update_commit_state(self) -> None:
        text = self._message.toPlainText().strip()
        self._commit_btn.setEnabled(bool(text) or self._amend.isChecked())

    def _say(self, text: str, error: bool = False) -> None:
        self._status_lbl.setText(text)
        self._status_lbl.setStyleSheet("color:#f87171;" if error else "color:#4ade80;")

    # ---- actions ----------------------------------------------------------
    def do_stage(self) -> None:
        if self._root is None:
            return
        paths = self.selected_paths() or self.checked_paths()
        result = stage(self._root, paths)
        self._say(result.message or f"Staged {len(paths)} path(s)", error=not result.ok)
        self.refresh()

    def do_unstage(self) -> None:
        if self._root is None:
            return
        paths = self.selected_paths() or self.checked_paths()
        result = unstage(self._root, paths)
        self._say(result.message or f"Unstaged {len(paths)} path(s)", error=not result.ok)
        self.refresh()

    def do_discard(self) -> None:
        if self._root is None:
            return
        paths = self.selected_paths() or self.checked_paths()
        if not paths:
            self._say("Select the files to discard first", error=True)
            return
        if bool(self._core.config.get("git.confirm_discard", True)):
            names = ", ".join(p.name for p in paths[:5]) + (" …" if len(paths) > 5 else "")
            answer = QMessageBox.question(
                self,
                "Discard changes",
                f"Throw away the changes in {names}? This cannot be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        result = discard(self._root, paths)
        self._say(result.message, error=not result.ok)
        self.refresh()
        self.repository_changed.emit(self._root)

    def do_commit(self) -> None:
        if self._root is None:
            return
        message = self._message.toPlainText().strip()
        paths = self.checked_paths() or None
        result = git_commit(self._root, message, paths=paths, amend=self._amend.isChecked())
        if not result.ok:
            self._say(result.message, error=True)
            return
        self._message.clear()
        self._amend.setChecked(False)
        self._say(result.output.splitlines()[0] if result.output else "Committed")
        self.refresh()
        self.repository_changed.emit(self._root)
        if self._push_after.isChecked():
            self.do_push()

    def do_push(self) -> None:
        if self._root is None:
            return
        result = push(self._root, set_upstream=not has_upstream(self._root))
        self._say(result.message or "Pushed", error=not result.ok)
        self.refresh()

    def do_pull(self) -> None:
        if self._root is None:
            return
        result = pull(self._root)
        self._say(result.message or "Up to date", error=not result.ok)
        self.refresh()

    def do_switch_branch(self) -> None:
        if self._root is None:
            return
        item = self._branches.currentItem()
        if item is None:
            self._say("Pick a branch first", error=True)
            return
        from nookfm.git.repo_ops import checkout

        result = checkout(self._root, str(item.data(Qt.ItemDataRole.UserRole)))
        self._say(result.message or "Switched", error=not result.ok)
        self.refresh()
        self.repository_changed.emit(self._root)

    def do_create_branch(self) -> None:
        if self._root is None:
            return
        result = create_branch(self._root, self._new_branch.text())
        if result.ok:
            self._new_branch.clear()
        self._say(result.message or "Branch created", error=not result.ok)
        self.refresh()

    def show_commit(self) -> None:
        if self._root is None:
            return
        item = self._history.currentItem()
        if item is None:
            return
        text = commit_diff(self._root, str(item.data(Qt.ItemDataRole.UserRole)))
        self._commit_view.setPlainText(text)

    def show_selected_diff(self) -> None:
        """Open the existing diff dialog for one changed file."""
        paths = self.selected_paths()
        if not paths:
            self._say("Select one file to see its diff", error=True)
            return
        from nookfm.ui.dialogs.diff import DiffDialog

        DiffDialog(self._core, paths[0], self).exec()
