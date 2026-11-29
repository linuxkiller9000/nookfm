"""Home page: pinned folders first, then the folders you visited most recently."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

RECENT_KEY = "design.home_recent"


def enabled(config: Any) -> bool:
    return bool(config.get("design.home_page", False))


def record_visit(config: Any, path: Path) -> None:
    """Remember a visited folder (newest first, no duplicates, capped). Does nothing when Home is off."""
    if not enabled(config):
        return
    limit = max(3, int(config.get("design.home_recent_limit", 12) or 12))
    text = str(path)
    current = [p for p in (config.get(RECENT_KEY, []) or []) if isinstance(p, str) and p != text]
    config.set(RECENT_KEY, ([text] + current)[:limit])


def clear_recent(config: Any) -> None:
    config.set(RECENT_KEY, [])


def home_paths(config: Any, pinned: list[str]) -> list[tuple[str, Path]]:
    """(section, path) pairs: pinned folders, then recent folders not already pinned. Missing folders are skipped."""
    out: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for text in pinned:
        p = Path(text)
        if str(p) not in seen and p.is_dir():
            seen.add(str(p))
            out.append(("Pinned", p))
    for text in config.get(RECENT_KEY, []) or []:
        p = Path(text)
        if str(p) not in seen and p.is_dir():
            seen.add(str(p))
            out.append(("Recent", p))
    return out


def home_entries(config: Any, pinned: list[str], stat: Callable[[Path], Optional[Any]]) -> list[Any]:
    entries = []
    for _section, p in home_paths(config, pinned):
        e = stat(p)
        if e is not None:
            entries.append(e)
    return entries
