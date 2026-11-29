"""Disk usage: how much space each item directly inside a folder takes."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


@dataclass(frozen=True)
class UsageItem:
    path: Path
    size: int
    is_dir: bool
    files: int = 1  # number of files counted (1 for a plain file)


def tree_size(path: Path, cancel: Optional[Callable[[], bool]] = None) -> tuple[int, int]:
    """(bytes, file count) of a folder, not following symlinks. Unreadable parts count as zero."""
    total = 0
    count = 0
    stack = [str(path)]
    while stack:
        if cancel is not None and cancel():
            break
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.is_symlink():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                            count += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return total, count


def scan_folder(
    root: Path,
    cancel: Optional[Callable[[], bool]] = None,
    progress: Optional[Callable[[UsageItem], None]] = None,
) -> list[UsageItem]:
    """Sizes of everything directly inside root, biggest first."""
    items: list[UsageItem] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return items
    for e in entries:
        if cancel is not None and cancel():
            break
        p = Path(e.path)
        try:
            if e.is_symlink():
                item = UsageItem(p, 0, False)
            elif e.is_dir(follow_symlinks=False):
                size, n = tree_size(p, cancel)
                item = UsageItem(p, size, True, n)
            else:
                item = UsageItem(p, e.stat(follow_symlinks=False).st_size, False)
        except OSError:
            continue
        items.append(item)
        if progress is not None:
            progress(item)
    items.sort(key=lambda i: (-i.size, i.path.name.lower()))
    return items
