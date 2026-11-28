"""Command palette: one box for every action, settings page and place.

Type a few letters, pick a row, press Enter. The ranking is a small subsequence
matcher, kept free of Qt so the ordering can be tested directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp


@dataclass
class PaletteCommand:
    """One runnable row: what it says, what it matches on, and what it does."""

    command_id: str
    title: str
    category: str
    run: Callable[[], None]
    keywords: str = ""
    shortcut: str = ""
    subtitle: str = ""

    def haystack(self) -> str:
        return " ".join(part for part in (self.title, self.category, self.keywords, self.subtitle) if part)


def fuzzy_score(query: str, text: str) -> Optional[int]:
    """Rank a match: higher is better, None means the query is not in the text.

    Every query character must appear in order; word starts score extra, and runs
    of adjacent characters score extra, so "swp" finds "Swap Split Panes".
    """
    q = (query or "").strip().lower()
    t = (text or "").lower()
    if not q:
        return 1
    if not t:
        return None
    score = 0
    position = 0
    previous = -2
    for char in q:
        found = t.find(char, position)
        if found < 0:
            return None
        if found == previous + 1:
            score += 6
        if found == 0 or t[found - 1] in " .-_/(":
            score += 4
        score += 1
        previous = found
        position = found + 1
    score += max(0, 6 - (len(t) - len(q)) // 8)
    if t.startswith(q):
        score += 10
    return score


def rank_commands(query: str, commands: Iterable[PaletteCommand]) -> list[PaletteCommand]:
    """Best matches first; the original order breaks ties."""
    if not (query or "").strip():
        return list(commands)
    scored: list[tuple[int, int, PaletteCommand]] = []
    needle = (query or "").strip().lower()
    for order, command in enumerate(commands):
        score = fuzzy_score(query, f"{command.title} {command.category}")
        if score is None:
            # Keywords and descriptions only count when the query appears in them whole,
            # otherwise a long description matches almost anything letter by letter.
            if not (needle and needle in (command.keywords or "").lower()):
                continue
            score = 2
        scored.append((score, -order, command))
    scored.sort(key=lambda item: (item[0], -len(item[2].title), item[1]), reverse=True)
    return [command for _, _, command in scored]


class CommandPalette(QDialog):
    """The palette window itself."""

    def __init__(self, core: NookCoreApp, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._core = core
        self._commands: list[PaletteCommand] = []
        self.setWindowTitle("Command Palette")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.resize(560, 420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(8)

        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a command, a setting or an action")
        self.input.textChanged.connect(self._refilter)
        self.input.installEventFilter(self)
        lay.addWidget(self.input)

        self.results = QListWidget()
        self.results.setObjectName("PaletteResults")
        self.results.itemActivated.connect(lambda *_: self.run_current())
        lay.addWidget(self.results, 1)

        self.hint = QLabel("Enter runs the highlighted command · Esc closes")
        self.hint.setObjectName("MutedLabel")
        lay.addWidget(self.hint)

    # ---- contents --------------------------------------------------
    def set_commands(self, commands: Iterable[PaletteCommand]) -> None:
        self._commands = list(commands)
        self._refilter(self.input.text())

    def commands(self) -> list[PaletteCommand]:
        return list(self._commands)

    def visible_commands(self) -> list[PaletteCommand]:
        out: list[PaletteCommand] = []
        for row in range(self.results.count()):
            command = self.results.item(row).data(Qt.ItemDataRole.UserRole)
            if command is not None:
                out.append(command)
        return out

    def _refilter(self, text: str) -> None:
        matches = rank_commands(text, self._commands)
        self.results.clear()
        for command in matches:
            label = command.title
            if command.shortcut:
                label = f"{label}    {command.shortcut}"
            item = QListWidgetItem(f"{label}    ·  {command.category}")
            item.setData(Qt.ItemDataRole.UserRole, command)
            item.setToolTip(command.subtitle or command.keywords or command.title)
            self.results.addItem(item)
        if matches:
            self.results.setCurrentRow(0)
        self.hint.setText(
            f"{len(matches)} of {len(self._commands)} · Enter runs the highlighted command · Esc closes"
        )

    # ---- running ---------------------------------------------------
    def run_current(self) -> None:
        command = self.current_command()
        if command is None:
            return
        self.accept()
        try:
            command.run()
        except Exception:
            pass

    def current_command(self) -> Optional[PaletteCommand]:
        item = self.results.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is self.input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                delta = 1 if key == Qt.Key.Key_Down else -1
                row = self.results.currentRow() + delta
                row = max(0, min(row, self.results.count() - 1))
                self.results.setCurrentRow(row)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run_current()
                return True
            if key == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(watched, event)


def window_commands(window) -> list[PaletteCommand]:
    """Everything the palette can run: shortcuts, settings pages, and a few places."""
    commands: list[PaletteCommand] = []
    manager = getattr(window, "_shortcut_manager", None)
    resolved = []
    if manager is not None:
        try:
            resolved = manager.resolved_shortcuts()
        except Exception:
            resolved = []
    for entry in resolved:
        action_id = entry.action_id
        commands.append(
            PaletteCommand(
                command_id=f"action:{action_id}",
                title=entry.label,
                category=entry.category,
                keywords=f"{entry.description} {action_id}",
                shortcut=str(entry.sequence or ""),
                subtitle=entry.description,
                run=lambda aid=action_id: window.run_shortcut_action(aid),
            )
        )

    for title in _settings_page_titles():
        commands.append(
            PaletteCommand(
                command_id=f"settings:{title}",
                title=f"Settings: {title}",
                category="Settings",
                keywords=f"preferences {title}",
                subtitle=f"Open the {title} settings page",
                run=lambda name=title: window.open_settings_page(name),
            )
        )

    commands.append(
        PaletteCommand(
            command_id="place:home",
            title="Go to Home",
            category="Places",
            keywords="home folder",
            run=lambda: window.navigate_to(Path.home()),
        )
    )
    commands.append(
        PaletteCommand(
            command_id="view:grid",
            title="Grid View",
            category="View",
            keywords="icons thumbnails grid",
            run=lambda: window.set_view_mode("grid"),
        )
    )
    commands.append(
        PaletteCommand(
            command_id="view:detailed",
            title="Detailed List View",
            category="View",
            keywords="list details columns",
            run=lambda: window.set_view_mode("detailed"),
        )
    )
    return commands


def _settings_page_titles() -> list[str]:
    try:
        from nookfm.settings.window import PAGE_DESCRIPTIONS

        return sorted(PAGE_DESCRIPTIONS)
    except Exception:
        return []


def shortcut_sequence_for(core: NookCoreApp) -> str:
    from nookfm.core.config import DEFAULT_SHORTCUTS

    configured = dict(core.config.get("shortcuts", {}) or {})
    return str(configured.get("command_palette", DEFAULT_SHORTCUTS.get("command_palette", "Ctrl+K")) or "Ctrl+K")


def describe_shortcut(core: NookCoreApp) -> str:
    return QKeySequence(shortcut_sequence_for(core)).toString()
