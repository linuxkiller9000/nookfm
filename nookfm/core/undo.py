"""Undo stack for reversible file operations.

Every action a file manager performs on the user's data should be reversible with
one keystroke, the way Thunar's Ctrl+Z works. This module records one step per
completed operation (rename, move, copy, trash, create) and puts it back on
demand. Permanent delete stays out of the stack on purpose: it is not reversible.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

from nookfm.filesystem.trash import TrashedItem, TrashService

logger = logging.getLogger(__name__)

MAX_UNDO_STEPS = 50


class UndoAction:
    """One reversible file operation."""

    label: str = "Change"

    def undo(self) -> bool:
        """Put the operation back. Returns True when the filesystem agrees."""
        raise NotImplementedError

    def __str__(self) -> str:  # pragma: no cover - display only
        return self.label


@dataclass
class RenameAction(UndoAction):
    source: Path
    target: Path
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            self.label = f"Renamed {self.source.name} to {self.target.name}"

    def undo(self) -> bool:
        if not (self.target.exists() or self.target.is_symlink()):
            return False
        if self.source.exists() or self.source.is_symlink():
            return False
        self.target.rename(self.source)
        return True


@dataclass
class MoveAction(UndoAction):
    """pairs of (original location, current location)."""

    pairs: list[tuple[Path, Path]] = field(default_factory=list)
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            count = len(self.pairs)
            self.label = f"Moved {count} item{'s' if count != 1 else ''}"

    def undo(self) -> bool:
        restored = 0
        for source, current in reversed(self.pairs):
            if not (current.exists() or current.is_symlink()):
                continue
            if source.exists() or source.is_symlink():
                continue
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(source))
            restored += 1
        return restored == len(self.pairs)


@dataclass
class CopyAction(UndoAction):
    """Paths this session created by copying or duplicating."""

    created: list[Path] = field(default_factory=list)
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            count = len(self.created)
            self.label = f"Copied {count} item{'s' if count != 1 else ''}"

    def undo(self) -> bool:
        removed = 0
        for path in self.created:
            try:
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                elif path.exists() or path.is_symlink():
                    path.unlink()
                else:
                    continue
                removed += 1
            except OSError as exc:  # pragma: no cover - depends on permissions
                logger.warning("Undo could not remove %s: %s", path, exc)
        return removed == len(self.created)


@dataclass
class TrashAction(UndoAction):
    items: list[TrashedItem] = field(default_factory=list)
    trash: Optional[TrashService] = None
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            count = len(self.items)
            self.label = f"Moved {count} item{'s' if count != 1 else ''} to Trash"

    def undo(self) -> bool:
        if self.trash is None:
            return False
        restored = 0
        for item in reversed(self.items):
            try:
                self.trash.restore(item)
                restored += 1
            except OSError as exc:  # pragma: no cover - depends on permissions
                logger.warning("Undo could not restore %s: %s", item.original_path, exc)
        return restored == len(self.items)


@dataclass
class ReplaceUndo(UndoAction):
    """A copy or move that replaced existing items: undo the transfer, then bring the old items back from Trash."""

    inner: UndoAction
    replaced: list[TrashedItem] = field(default_factory=list)
    trash: Optional[TrashService] = None
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            self.label = f"{self.inner.label} (restores {len(self.replaced)} replaced item{'s' if len(self.replaced) != 1 else ''})"

    def undo(self) -> bool:
        ok = bool(self.inner.undo())
        if self.trash is None:
            return False
        for item in reversed(self.replaced):
            try:
                self.trash.restore(item)
            except OSError as exc:  # pragma: no cover - depends on permissions
                logger.warning("Undo could not restore replaced %s: %s", item.original_path, exc)
                ok = False
        return ok


@dataclass
class CreateAction(UndoAction):
    path: Path
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            kind = "folder" if self.path.is_dir() else "file"
            self.label = f"Created {kind} {self.path.name}"

    def undo(self) -> bool:
        if self.path.is_dir() and not self.path.is_symlink():
            # Never throw away work the user put inside it after creating it.
            try:
                if any(self.path.iterdir()):
                    return False
            except OSError:
                return False
            self.path.rmdir()
            return True
        if self.path.exists() or self.path.is_symlink():
            self.path.unlink()
            return True
        return False


class UndoStack(QObject):
    """Bounded stack of reversible operations for the whole application."""

    changed = Signal()

    def __init__(self, trash: Optional[TrashService] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._trash = trash
        self._stack: list[UndoAction] = []

    def push(self, action: UndoAction) -> None:
        if isinstance(action, (TrashAction, ReplaceUndo)) and action.trash is None:
            action.trash = self._trash
        self._stack.append(action)
        if len(self._stack) > MAX_UNDO_STEPS:
            del self._stack[: len(self._stack) - MAX_UNDO_STEPS]
        self.changed.emit()

    def can_undo(self) -> bool:
        return bool(self._stack)

    def depth(self) -> int:
        return len(self._stack)

    def next_label(self) -> str:
        return self._stack[-1].label if self._stack else ""

    def clear(self) -> None:
        if self._stack:
            self._stack.clear()
            self.changed.emit()

    def undo(self) -> tuple[bool, str]:
        """Undo the newest action. Returns (worked, label)."""
        if not self._stack:
            return False, ""
        action = self._stack.pop()
        self.changed.emit()
        try:
            worked = bool(action.undo())
        except OSError as exc:  # pragma: no cover - depends on permissions
            logger.warning("Undo failed for %s: %s", action.label, exc)
            worked = False
        if not worked:
            logger.info("Undo did not complete: %s", action.label)
        return worked, action.label
