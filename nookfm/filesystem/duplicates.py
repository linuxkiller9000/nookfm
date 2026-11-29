"""Find files with identical content: size first, then a head hash, then a full SHA-256.

Pure Python and Qt-free so it can run on a worker thread and be tested directly.
Symlinks are skipped so a link is never reported as a copy of its target.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

HEAD_BYTES = 64 * 1024
CHUNK = 1024 * 1024


@dataclass
class DuplicateGroup:
    size: int
    digest: str
    paths: list[Path] = field(default_factory=list)

    @property
    def wasted(self) -> int:
        """Bytes freed by keeping one copy."""
        return self.size * (len(self.paths) - 1)


def _hash_file(path: Path, limit: Optional[int], cancel: Callable[[], bool]) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            remaining = limit
            while True:
                if cancel():
                    return None
                n = CHUNK if remaining is None else min(CHUNK, remaining)
                if n == 0:
                    break
                block = fh.read(n)
                if not block:
                    break
                h.update(block)
                if remaining is not None:
                    remaining -= len(block)
    except OSError:
        return None
    return h.hexdigest()


def iter_files(root: Path, recursive: bool, include_hidden: bool) -> Iterable[Path]:
    stack = [Path(root)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    if not include_hidden and entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if recursive:
                                stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            yield Path(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue


def find_duplicates(
    root: Path,
    recursive: bool = True,
    min_size: int = 1,
    include_hidden: bool = False,
    cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[str], None] = lambda _msg: None,
) -> list[DuplicateGroup]:
    by_size: dict[int, list[Path]] = {}
    scanned = 0
    for path in iter_files(root, recursive, include_hidden):
        if cancel():
            return []
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size >= max(1, min_size):
            by_size.setdefault(size, []).append(path)
        scanned += 1
        if scanned % 500 == 0:
            progress(f"Scanned {scanned} files")
    candidates = {s: p for s, p in by_size.items() if len(p) > 1}

    groups: list[DuplicateGroup] = []
    done = 0
    total = sum(len(p) for p in candidates.values())
    for size, paths in candidates.items():
        heads: dict[str, list[Path]] = {}
        for p in paths:
            head = _hash_file(p, HEAD_BYTES, cancel)
            if cancel():
                return []
            if head is not None:
                heads.setdefault(head, []).append(p)
        for same_head in heads.values():
            if len(same_head) < 2:
                continue
            fulls: dict[str, list[Path]] = {}
            for p in same_head:
                full = _hash_file(p, None, cancel) if size > HEAD_BYTES else _hash_file(p, HEAD_BYTES, cancel)
                if cancel():
                    return []
                if full is not None:
                    fulls.setdefault(full, []).append(p)
            for digest, same in fulls.items():
                if len(same) > 1:
                    groups.append(DuplicateGroup(size, digest, sorted(same)))
        done += len(paths)
        progress(f"Compared {done} of {total} candidate files")
    groups.sort(key=lambda g: g.wasted, reverse=True)
    return groups
