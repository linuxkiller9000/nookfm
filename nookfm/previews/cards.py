"""What a shortcut file points at, read without Qt and without touching the network.

The card thumbnails are drawn by nookfm/ui/cards.py; this module only answers the
question "which URL does this file stand for, and what should the card call it".
"""

from __future__ import annotations

import plistlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

LINK_SUFFIXES = (".url", ".webloc", ".desktop", ".link")

_URL_LINE = re.compile(r"^(?:https?|ftp|file)://\S+$", re.IGNORECASE)


@dataclass(frozen=True)
class LinkInfo:
    """A shortcut file's target, with the bits a card needs."""

    path: Path
    url: str
    title: str = ""
    icon: str = ""

    @property
    def host(self) -> str:
        host = urlsplit(self.url).hostname or ""
        return host[4:] if host.startswith("www.") else host

    @property
    def label(self) -> str:
        """The shortcut's own name: its title, else the file name, else the site."""
        return self.title.strip() or self.path.stem or self.host or self.url

    @property
    def target(self) -> str:
        """The path part of the URL, shortened so it fits on a card."""
        parts = urlsplit(self.url)
        rest = parts.path or ""
        if parts.query:
            rest += "?" + parts.query
        if rest in ("", "/"):
            return self.host or self.url
        if len(rest) > 34:
            rest = rest[:31] + "..."
        return rest


def is_link_file(path: Path) -> bool:
    return path.suffix.lower() in LINK_SUFFIXES


def read_link(path: Path) -> Optional[LinkInfo]:
    """Parse a .url, .webloc, .desktop or .link file. None when it holds no URL."""
    suffix = path.suffix.lower()
    if suffix not in LINK_SUFFIXES:
        return None
    if suffix == ".webloc":
        return _read_webloc(path)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if suffix == ".url":
        return _read_keyed(path, text)
    return _read_desktop(path, text)


def _clean_url(raw: str) -> str:
    url = (raw or "").strip().strip('"').strip()
    if not url or url.lower().startswith(("mailto:", "javascript:")):
        return ""
    if "://" not in url and not url.startswith(("file:", "/")):
        return ""
    return url


def _read_keyed(path: Path, text: str) -> Optional[LinkInfo]:
    """.url files: INI-ish `URL=` and `IconFile=`, or a bare URL on its own line."""
    url = ""
    icon = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("[", ";", "#")):
            continue
        if "=" not in stripped:
            if not url and _URL_LINE.match(stripped):
                url = stripped
            continue
        key, _, value = stripped.partition("=")
        key = key.strip().lower()
        if key == "url" and not url:
            url = _clean_url(value)
        elif key in ("iconfile", "icon") and not icon:
            icon = value.strip().strip('"')
    if not url:
        return None
    return LinkInfo(path=path, url=url, icon=icon)


def _read_webloc(path: Path) -> Optional[LinkInfo]:
    try:
        data = plistlib.loads(path.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    url = _clean_url(str(data.get("URL", "") or ""))
    if not url:
        return None
    return LinkInfo(path=path, url=url)


def _read_desktop(path: Path, text: str) -> Optional[LinkInfo]:
    """Desktop entries of type Link carry a URL; launchers without one are left alone."""
    keys: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "[")) or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        keys.setdefault(key.strip().lower(), value.strip())
    url = _clean_url(keys.get("url", ""))
    if url:
        return LinkInfo(
            path=path,
            url=url,
            title=keys.get("name", ""),
            icon=keys.get("icon", ""),
        )
    return None
