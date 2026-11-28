"""Real application icons for AppImages, .desktop launchers and Windows programs.

A file manager should show the program's own icon, not a generic file tile. Each
kind is read from the file itself and cached on disk, so the second look is free:

- ``.desktop``: the ``Icon=`` key, either an absolute path or a theme icon name.
- ``.AppImage``: the ``.DirIcon`` inside the image, extracted with the AppImage's
  own ``--appimage-extract`` (no extra tool needed).
- ``.exe`` / ``.msi`` / ``.dll`` / ``.lnk``: the embedded icon, read with
  ``wrestool``/``icotool`` from icoutils when those are installed.

Anything that cannot be read returns None so the caller keeps the pack icon.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

WINDOWS_SUFFIXES = {".exe", ".dll", ".msi", ".lnk", ".ico"}
CACHE_DIR_NAME = "app-icons"


def cache_dir(base: Path | None = None) -> Path:
    root = base or (Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "nookfm")
    folder = root / CACHE_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _cache_key(path: Path) -> str:
    try:
        stat = path.stat()
        seed = f"{path}:{stat.st_mtime_ns}:{stat.st_size}"
    except OSError:
        seed = str(path)
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:20]


def _existing_cached(path: Path, base: Path | None = None) -> Optional[Path]:
    folder = cache_dir(base)
    for suffix in (".png", ".svg", ".xpm", ".ico"):
        candidate = folder / f"{_cache_key(path)}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def _save_cached(path: Path, source: Path, base: Path | None = None) -> Optional[Path]:
    folder = cache_dir(base)
    target = folder / f"{_cache_key(path)}{source.suffix.lower() or '.png'}"
    try:
        shutil.copyfile(source, target)
        return target
    except OSError:
        return None


def desktop_icon(desktop_file: Path) -> Optional[Path]:
    """The Icon= value of a .desktop file, as a real file when it points at one."""
    try:
        text = desktop_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    icon_value = ""
    in_entry = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_entry = stripped == "[Desktop Entry]"
            continue
        if in_entry and stripped.lower().startswith("icon="):
            icon_value = stripped.split("=", 1)[1].strip()
            break
    if not icon_value:
        return None
    candidate = Path(icon_value)
    if candidate.is_absolute() and candidate.is_file():
        return candidate
    if candidate.suffix and candidate.is_file():
        return candidate
    return find_theme_icon(icon_value)


def find_theme_icon(name: str, extra_dirs: tuple[Path, ...] = ()) -> Optional[Path]:
    """Look for a theme icon by name in the usual freedesktop icon folders."""
    if not name or "/" in name:
        return None
    roots = [
        Path.home() / ".local" / "share" / "icons",
        Path("/usr/share/icons"),
        Path("/usr/share/pixmaps"),
        *extra_dirs,
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for suffix in (".svg", ".png", ".xpm"):
            direct = root / f"{name}{suffix}"
            if direct.is_file():
                return direct
        for suffix in (".svg", ".png", ".xpm"):
            try:
                for match in root.rglob(f"{name}{suffix}"):
                    if match.is_file():
                        return match
            except OSError:
                continue
    return None


def appimage_icon(appimage: Path, base: Path | None = None, timeout: float = 20.0) -> Optional[Path]:
    """The .DirIcon inside an AppImage, extracted once and cached."""
    cached = _existing_cached(appimage, base)
    if cached is not None:
        return cached
    if not os.access(appimage, os.X_OK):
        return None
    with tempfile.TemporaryDirectory(prefix="nookfm-appimage-") as tmp:
        try:
            subprocess.run(
                [str(appimage), "--appimage-extract", ".DirIcon"],
                cwd=tmp,
                capture_output=True,
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        extracted = Path(tmp) / "squashfs-root" / ".DirIcon"
        if not extracted.is_file():
            # Some images only carry a named icon; try the whole tree once.
            try:
                subprocess.run(
                    [str(appimage), "--appimage-extract", "*.png"],
                    cwd=tmp,
                    capture_output=True,
                    timeout=timeout,
                )
            except (OSError, subprocess.SubprocessError):
                return None
            candidates = sorted((Path(tmp) / "squashfs-root").rglob("*.png"))
            if not candidates:
                return None
            extracted = candidates[0]
        return _save_cached(appimage, extracted, base)


def windows_icon(executable: Path, base: Path | None = None) -> Optional[Path]:
    """Extract the embedded icon from a PE file with icoutils, when installed."""
    cached = _existing_cached(executable, base)
    if cached is not None:
        return cached
    wrestool = shutil.which("wrestool")
    icotool = shutil.which("icotool")
    if not wrestool or not icotool:
        return None
    with tempfile.TemporaryDirectory(prefix="nookfm-peicon-") as tmp:
        ico = Path(tmp) / "icon.ico"
        try:
            with ico.open("wb") as handle:
                subprocess.run(
                    [wrestool, "-x", "-t", "14", str(executable)],
                    stdout=handle,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                )
        except (OSError, subprocess.SubprocessError):
            return None
        if not ico.is_file() or ico.stat().st_size == 0:
            return None
        png_dir = Path(tmp) / "png"
        png_dir.mkdir()
        try:
            subprocess.run(
                [icotool, "-x", "-o", str(png_dir), str(ico)],
                capture_output=True,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        pngs = sorted(png_dir.glob("*.png"), key=lambda p: p.stat().st_size, reverse=True)
        if not pngs:
            return None
        return _save_cached(executable, pngs[0], base)


def icon_for_path(path: Path, base: Path | None = None) -> Optional[Path]:
    """The best real icon file for an application-like path, or None."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".desktop":
            cached = _existing_cached(path, base)
            if cached is not None:
                return cached
            resolved = desktop_icon(path)
            if resolved is None:
                return None
            return _save_cached(path, resolved, base)
        if path.name.lower().endswith(".appimage"):
            return appimage_icon(path, base)
        if suffix in WINDOWS_SUFFIXES:
            return windows_icon(path, base)
    except Exception:  # icons must never break a listing
        logger.debug("icon extraction failed for %s", path, exc_info=True)
    return None


def clear_cache(base: Path | None = None) -> int:
    """Delete every cached extracted icon. Returns how many files were removed."""
    folder = cache_dir(base)
    removed = 0
    for item in folder.iterdir():
        try:
            if item.is_file():
                item.unlink()
                removed += 1
        except OSError:
            continue
    return removed
