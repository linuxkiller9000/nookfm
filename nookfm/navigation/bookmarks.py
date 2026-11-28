"""Persistent bookmarks, favorites/starred items, and custom sidebar shortcuts."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths

logger = logging.getLogger(__name__)


@dataclass
class BookmarkItem:
    name: str
    path: str
    kind: str = "bookmark"  # "bookmark", "favorite", "custom", "network"
    icon: str = ""
    item_type: str = "path"  # "path" (file or directory) | "command"
    command: str = ""
    working_dir: str = ""
    run_in_terminal: bool = False


class BookmarkService:
    """Manages bookmarks, favorites/starred items, and custom file/folder/command shortcuts."""

    def __init__(self, paths: AppPaths, events: EventBus) -> None:
        self._file = paths.bookmarks_file
        self._events = events
        self._items: list[BookmarkItem] = []
        self.load()

    def load(self) -> None:
        if not self._file.is_file():
            self._items = []
            return
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                valid_fields = set(BookmarkItem.__dataclass_fields__.keys())
                loaded: list[BookmarkItem] = []
                for item in raw:
                    if isinstance(item, dict) and "path" in item:
                        filtered = {k: v for k, v in item.items() if k in valid_fields}
                        loaded.append(BookmarkItem(**filtered))
                self._items = loaded
        except Exception:
            logger.exception("Failed to load bookmarks")
            self._items = []

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(
            json.dumps([asdict(item) for item in self._items], indent=2) + "\n",
            encoding="utf-8",
        )
        self._events.emit("bookmarks.changed", self._items)

    def list_by_kind(self, kind: str) -> list[BookmarkItem]:
        return [item for item in self._items if item.kind == kind]

    def all_items(self) -> list[BookmarkItem]:
        return list(self._items)

    def get_item(self, path_key: str, kind: Optional[str] = None) -> Optional[BookmarkItem]:
        for item in self._items:
            if item.path == path_key and (kind is None or item.kind == kind):
                return item
        return None

    def add(self, path: Path, name: Optional[str] = None, kind: str = "bookmark", icon: str = "") -> BookmarkItem:
        path_str = str(path)
        for existing in self._items:
            if existing.path == path_str and existing.kind == kind and existing.item_type == "path":
                return existing
        item = BookmarkItem(
            name=name or path.name or path_str,
            path=path_str,
            kind=kind,
            icon=icon,
            item_type="path",
        )
        self._items.append(item)
        self.save()
        return item

    def add_command(
        self,
        name: str,
        command: str,
        working_dir: str = "",
        run_in_terminal: bool = False,
        kind: str = "custom",
        icon: str = "⌘",
    ) -> BookmarkItem:
        clean_cmd = command.strip()
        if not clean_cmd:
            raise ValueError("Command cannot be empty")
        clean_name = name.strip() or clean_cmd.split()[0]
        cmd_id = f"cmd:{uuid.uuid4().hex[:10]}"
        item = BookmarkItem(
            name=clean_name,
            path=cmd_id,
            kind=kind,
            icon=icon,
            item_type="command",
            command=clean_cmd,
            working_dir=working_dir.strip(),
            run_in_terminal=bool(run_in_terminal),
        )
        self._items.append(item)
        self.save()
        return item

    def update_item(
        self,
        path_key: str,
        *,
        name: Optional[str] = None,
        new_path: Optional[str] = None,
        command: Optional[str] = None,
        working_dir: Optional[str] = None,
        run_in_terminal: Optional[bool] = None,
        item_type: Optional[str] = None,
        kind: Optional[str] = None,
    ) -> Optional[BookmarkItem]:
        for item in self._items:
            if item.path == path_key and (kind is None or item.kind == kind):
                if name is not None and name.strip():
                    item.name = name.strip()
                if item_type is not None:
                    item.item_type = item_type
                if new_path is not None and new_path.strip():
                    item.path = new_path.strip()
                if command is not None:
                    item.command = command.strip()
                if working_dir is not None:
                    item.working_dir = working_dir.strip()
                if run_in_terminal is not None:
                    item.run_in_terminal = bool(run_in_terminal)
                self.save()
                return item
        return None

    def remove(self, path: str, kind: Optional[str] = None) -> bool:
        before = len(self._items)
        self._items = [
            item
            for item in self._items
            if not (item.path == path and (kind is None or item.kind == kind))
        ]
        if len(self._items) != before:
            self.save()
            return True
        return False

    def is_favorite(self, path: Path) -> bool:
        target = str(path)
        return any(item.path == target and item.kind == "favorite" for item in self._items)

    def toggle_favorite(self, path: Path) -> bool:
        if self.is_favorite(path):
            self.remove(str(path), kind="favorite")
            return False
        self.add(path, kind="favorite")
        return True

    def reorder(self, kind: str, ordered_paths: list[str]) -> None:
        others = [item for item in self._items if item.kind != kind]
        by_path = {item.path: item for item in self._items if item.kind == kind}
        reordered = [by_path[p] for p in ordered_paths if p in by_path]
        for p, item in by_path.items():
            if item not in reordered:
                reordered.append(item)
        self._items = others + reordered
        self.save()
