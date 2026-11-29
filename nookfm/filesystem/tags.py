"""Tags and stars for files and folders.

Tags are stored in the file's own freedesktop metadata (``metadata::nookfm-tags``
through gio), so they travel with the file and survive a move or rename on the
same filesystem. Where gio metadata is unavailable the same tags are kept in
NookFM's config keyed by path, which works locally but does not follow a move.

A star is just the reserved tag ``starred``.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

META_KEY = "metadata::nookfm-tags"
CONFIG_KEY = "files.tags"
STAR_TAG = "starred"


def _gio() -> str | None:
    return shutil.which("gio")


def _run(args: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _config_map(config: Any) -> dict[str, list[str]]:
    try:
        value = config.get(CONFIG_KEY, {}) or {}
    except Exception:  # noqa: BLE001 - config may not be ready
        return {}
    out: dict[str, list[str]] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, (list, tuple)):
                out[str(k)] = [str(t) for t in v]
            elif isinstance(v, str) and v:
                out[str(k)] = [t for t in v.split(",") if t]
    return out


def _config_store(config: Any, path: Path, tags: list[str]) -> None:
    data = _config_map(config)
    key = str(path)
    if tags:
        data[key] = tags
    else:
        data.pop(key, None)
    try:
        config.set(CONFIG_KEY, data)
    except Exception:  # noqa: BLE001
        logger.debug("could not store tags for %s", path, exc_info=True)


def clean_tag(tag: str) -> str:
    """Tags are lower-case words; commas and colons break gio stringv values."""
    return str(tag).replace(",", " ").replace(":", " ").strip().lower()


def parse_meta(raw: str) -> list[str]:
    """gio stringv values come back bracketed and comma separated: [work, 2024]."""
    text = (raw or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    return [t.strip() for t in text.split(",") if t.strip()]


def get_tags_fast(path: Path, config: Any) -> list[str]:
    """Tags NookFM stored in its own config: one dict lookup, no subprocess.

    Painting a list cell must never spawn `gio`. Tags written by other apps
    (extended attributes) still show through get_tags(), used by actions.
    """
    try:
        value = config.get(CONFIG_KEY, {}) or {}
    except Exception:  # noqa: BLE001
        return []
    raw = value.get(str(path)) if isinstance(value, dict) else None
    if isinstance(raw, (list, tuple)):
        return [str(t) for t in raw]
    if isinstance(raw, str) and raw:
        return [t for t in raw.split(",") if t]
    return []


def get_tags(path: Path, config: Any) -> list[str]:
    gio = _gio()
    if gio:
        proc = _run([gio, "info", "-a", META_KEY, str(path)])
        if proc is not None and proc.returncode == 0:
            for line in proc.stdout.splitlines():
                line = line.strip()
                if line.startswith(META_KEY) and ":" in line:
                    found = parse_meta(line.split(":", 1)[1])
                    if found:
                        return found
    return list(_config_map(config).get(str(path), []))


def set_tags(path: Path, config: Any, tags: Iterable[str]) -> list[str]:
    seen: list[str] = []
    for tag in tags:
        value = clean_tag(tag)
        if value and value not in seen:
            seen.append(value)
    gio = _gio()
    if gio:
        _run([gio, "set", "-t", "stringv", str(path), META_KEY, ",".join(seen)])
    _config_store(config, path, seen)
    return seen


def add_tag(path: Path, config: Any, tag: str) -> list[str]:
    tags = get_tags(path, config)
    value = clean_tag(tag)
    if value and value not in tags:
        tags.append(value)
    return set_tags(path, config, tags)


def remove_tag(path: Path, config: Any, tag: str) -> list[str]:
    value = clean_tag(tag)
    return set_tags(path, config, [t for t in get_tags(path, config) if t != value])


def bulk_set_tags(paths: Iterable[Path], config: Any, tags: Iterable[str]) -> int:
    """Clear or set the same tags on many files with one config write.

    `set_tags` shells out to gio per file; for a whole selection that is what
    made "Clear All Tags" crawl. Here the config map is written once and gio is
    told only about files that had tags.
    """
    value = [clean_tag(t) for t in tags]
    value = [t for i, t in enumerate(value) if t and t not in value[:i]]
    gio = _gio()
    data = _config_map(config)
    changed = 0
    for path in paths:
        path = Path(path)
        if gio:
            _run([gio, "set", "-t", "stringv", str(path), META_KEY, ",".join(value)])
        key = str(path)
        if value:
            data[key] = list(value)
        else:
            data.pop(key, None)
        changed += 1
    try:
        config.set(CONFIG_KEY, data)
    except Exception:  # noqa: BLE001
        logger.debug("could not store bulk tags", exc_info=True)
    return changed


def follow_move(old: Path, new: Path, config: Any) -> list[str]:
    """Keep a moved or renamed file's tags attached to its new path.

    gio metadata travels with the file itself, but the config fallback is keyed
    by path, so a move has to re-key it or the tags are lost.
    """
    old, new = Path(old), Path(new)
    tags = get_tags(old, config)
    data = _config_map(config)
    if str(old) in data:
        data.pop(str(old), None)
    # Moving or renaming a folder: everything tagged inside it moves with it.
    prefix = str(old).rstrip("/") + "/"
    for key in [k for k in data if k.startswith(prefix)]:
        data[str(new) + "/" + key[len(prefix):]] = data.pop(key)
    if tags:
        data[str(new)] = tags
        gio = _gio()
        if gio:
            _run([gio, "set", "-t", "stringv", str(new), META_KEY, ",".join(tags)])
    try:
        config.set(CONFIG_KEY, data)
    except Exception:  # noqa: BLE001
        logger.debug("could not follow tags from %s to %s", old, new, exc_info=True)
    return tags


def is_starred(path: Path, config: Any) -> bool:
    return STAR_TAG in get_tags(path, config)


def toggle_star(path: Path, config: Any) -> bool:
    if is_starred(path, config):
        remove_tag(path, config, STAR_TAG)
        return False
    add_tag(path, config, STAR_TAG)
    return True


def all_tags(config: Any) -> dict[str, int]:
    """Every tag in use with a count, starred excluded (it has its own view)."""
    counts: dict[str, int] = {}
    for tags in _config_map(config).values():
        for tag in tags:
            if tag == STAR_TAG:
                continue
            counts[tag] = counts.get(tag, 0) + 1
    return dict(sorted(counts.items()))


def tagged_paths(config: Any, tag: str) -> list[Path]:
    value = clean_tag(tag)
    return [Path(key) for key, tags in _config_map(config).items() if value in tags and Path(key).exists()]
