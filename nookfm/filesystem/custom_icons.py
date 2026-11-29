"""Per-file and per-folder custom icons.

The choice is stored in the file's own freedesktop metadata
(``metadata::custom-icon`` through gio), so it travels with the file and other
file managers that honour the spec show the same icon. Where gio metadata is not
available (no gvfs, a filesystem without metadata support), the same choice is
kept in NookFM's config so it still works, just locally.
"""

from __future__ import annotations

import logging
import queue
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

META_KEY = "metadata::custom-icon"
CONFIG_KEY = "icons.custom"


def _gio() -> Optional[str]:
    return shutil.which("gio")


def _run(args: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _config_map(config: Any) -> dict[str, str]:
    try:
        value = config.get(CONFIG_KEY, {}) or {}
    except Exception:
        return {}
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    return {}


def _config_set(config: Any, path: Path, icon: Optional[str]) -> None:
    mapping = _config_map(config)
    if icon:
        mapping[str(path)] = icon
    else:
        mapping.pop(str(path), None)
    try:
        config.set(CONFIG_KEY, mapping)
    except Exception:
        logger.debug("could not persist custom icon for %s", path, exc_info=True)


def read_gio_icon(path: Path) -> Optional[str]:
    """The metadata::custom-icon value for a path, or None."""
    gio = _gio()
    if not gio:
        return None
    proc = _run([gio, "info", "-a", META_KEY, str(path)])
    if proc is None or proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith(META_KEY):
            _, _, value = stripped.partition(":")
            value = value.strip()
            return value or None
    return None


def write_gio_icon(path: Path, icon: Path | None) -> bool:
    """Set (or clear) metadata::custom-icon. False when gio cannot do it."""
    gio = _gio()
    if not gio:
        return False
    if icon is None:
        proc = _run([gio, "set", "-t", "unset", str(path), META_KEY])
        return proc is not None and proc.returncode == 0
    proc = _run([gio, "set", str(path), META_KEY, icon.resolve().as_uri()])
    return proc is not None and proc.returncode == 0


# Asking gio costs a subprocess per path. Views ask for every row's icon on the UI thread, so the
# UI path reads a cache that one background worker fills; the first paint uses the config copy only.
_GIO_CACHE_MAX = 20000
_gio_cache: dict[str, Optional[str]] = {}
_gio_queue: "queue.Queue[Path]" = queue.Queue()
_gio_queued: set[str] = set()
_gio_lock = threading.Lock()
_gio_worker: Optional[threading.Thread] = None


def _gio_worker_loop() -> None:
    while True:
        path = _gio_queue.get()
        try:
            value = read_gio_icon(path)
        except Exception:
            value = None
        with _gio_lock:
            if len(_gio_cache) >= _GIO_CACHE_MAX:
                _gio_cache.clear()
            _gio_cache[str(path)] = value
            _gio_queued.discard(str(path))


def _cached_gio_icon(path: Path) -> Optional[str]:
    """Cached metadata value; queues a background lookup on a miss and returns None meanwhile."""
    global _gio_worker
    key = str(path)
    with _gio_lock:
        if key in _gio_cache:
            return _gio_cache[key]
        if key in _gio_queued or not _gio():
            return None
        _gio_queued.add(key)
        if _gio_worker is None or not _gio_worker.is_alive():
            _gio_worker = threading.Thread(target=_gio_worker_loop, name="nookfm-gio-icons", daemon=True)
            _gio_worker.start()
    _gio_queue.put(path)
    return None


def forget_gio_icon(path: Path) -> None:
    with _gio_lock:
        _gio_cache.pop(str(path), None)


def get_custom_icon(path: Path, config: Any = None, blocking: bool = True) -> Optional[Path]:
    """The icon chosen for this path, from gio metadata first, then config.

    blocking=False (used while painting lists) never runs gio on the calling thread.
    """
    raw = read_gio_icon(path) if blocking else _cached_gio_icon(path)
    if raw:
        candidate = _uri_to_path(raw)
        if candidate is not None and candidate.is_file():
            return candidate
    if config is not None:
        stored = _config_map(config).get(str(path))
        if stored:
            candidate = Path(stored).expanduser()
            if candidate.is_file():
                return candidate
    return None


def set_custom_icon(path: Path, icon: Path, config: Any = None) -> bool:
    """Store an icon for this path. Returns False only when neither store worked."""
    if not icon.is_file():
        return False
    stored_in_metadata = write_gio_icon(path, icon)
    forget_gio_icon(path)
    if config is not None:
        # Keep the config copy in step so a missing gvfs never loses the choice.
        _config_set(config, path, str(icon.resolve()))
    return bool(stored_in_metadata or config is not None)


def clear_custom_icon(path: Path, config: Any = None) -> None:
    """Reset a path back to its default icon."""
    write_gio_icon(path, None)
    forget_gio_icon(path)
    if config is not None:
        _config_set(config, path, None)


def _uri_to_path(value: str) -> Optional[Path]:
    value = value.strip()
    if value.startswith("file://"):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(value)
        return Path(unquote(parsed.path))
    if value.startswith("/"):
        return Path(value)
    return None
