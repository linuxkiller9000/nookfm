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
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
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
