"""Bulk toolkit logic: what a batch tag, archive or convert would do, before it does it.

Kept free of Qt so the decisions can be tested without a window.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from nookfm.filesystem.tags import STAR_TAG, clean_tag

ARCHIVE_FORMATS: tuple[tuple[str, str], ...] = (
    ("zip", "ZIP (.zip)"),
    ("tar.gz", "Tarball (.tar.gz)"),
    ("7z", "7-Zip (.7z)"),
    ("tar", "Tarball, uncompressed (.tar)"),
)

CONVERT_FORMATS: tuple[str, ...] = ("mp4", "webm", "mp3", "wav", "png", "jpg", "webp", "pdf", "txt", "md")


@dataclass(frozen=True)
class SelectionSummary:
    files: int
    folders: int
    total_bytes: int
    by_extension: dict[str, int] = field(default_factory=dict)

    @property
    def count(self) -> int:
        return self.files + self.folders

    @property
    def size_label(self) -> str:
        total = float(self.total_bytes)
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if total < 1024 or unit == "TiB":
                return f"{total:.0f} {unit}" if unit == "B" else f"{total:.1f} {unit}"
            total /= 1024
        return f"{self.total_bytes} B"


def summarize_selection(paths: Iterable[Path]) -> SelectionSummary:
    files = folders = 0
    total = 0
    by_ext: dict[str, int] = {}
    for path in paths:
        ext = path.suffix.lower().lstrip(".") or "none"
        try:
            if path.is_dir():
                folders += 1
                continue
            size = path.stat().st_size
        except OSError:
            continue
        files += 1
        total += size
        by_ext[ext] = by_ext.get(ext, 0) + 1
    return SelectionSummary(files=files, folders=folders, total_bytes=total, by_extension=by_ext)


def merge_tags(current: Iterable[str], add: Iterable[str] = (), remove: Iterable[str] = (), star: Optional[bool] = None) -> list[str]:
    """The tag list after a bulk change: adds first, removals win, star is a flag tag."""
    tags = [str(t) for t in current]
    for raw in add:
        tag = clean_tag(raw)
        if tag and tag not in tags:
            tags.append(tag)
    drop = {clean_tag(t) for t in remove if clean_tag(t)}
    tags = [t for t in tags if t not in drop]
    if star is True and STAR_TAG not in tags:
        tags.append(STAR_TAG)
    elif star is False:
        tags = [t for t in tags if t != STAR_TAG]
    return tags


def archive_stem(paths: Iterable[Path]) -> str:
    """One name for the archive: the single item's name, else the folder plus a count."""
    items = list(paths)
    if not items:
        return "selection"
    if len(items) == 1:
        return items[0].stem or items[0].name
    parent = items[0].parent.name or "selection"
    return f"{parent}-{len(items)}-items"


def archive_name(paths: Iterable[Path], fmt: str, directory: Optional[Path] = None) -> Path:
    """Where the archive lands, without overwriting anything already there."""
    items = list(paths)
    base_dir = Path(directory) if directory is not None else (items[0].parent if items else Path.home())
    suffix = "." + fmt.lower().lstrip(".")
    candidate = base_dir / f"{archive_stem(items)}{suffix}"
    if not candidate.exists():
        return candidate
    for index in range(2, 1000):
        alt = base_dir / f"{archive_stem(items)}-{index}{suffix}"
        if not alt.exists():
            return alt
    return candidate


def conversion_targets(paths: Iterable[Path], fmt: str) -> tuple[list[Path], list[Path]]:
    """Split the selection into files that can become this format and those that cannot."""
    target = fmt.lower().lstrip(".")
    ok: list[Path] = []
    blocked: list[Path] = []
    for path in paths:
        if path.is_dir():
            blocked.append(path)
            continue
        current = path.suffix.lower().lstrip(".")
        if not current or current == target:
            blocked.append(path)
            continue
        ok.append(path)
    return ok, blocked


def suggested_formats(paths: Iterable[Path]) -> list[str]:
    """Formats worth offering first, based on what the selection mostly is."""
    media = {"mp4", "mkv", "webm", "mov", "avi", "mp3", "wav", "flac", "ogg", "opus", "m4a"}
    images = {"png", "jpg", "jpeg", "webp", "avif", "heic", "gif", "bmp", "tiff"}
    keys = {p.suffix.lower().lstrip(".") for p in paths if p.suffix}
    ordered: list[str] = []
    if keys & media:
        ordered += ["mp4", "webm", "mp3", "wav"]
    if keys & images:
        ordered += ["png", "jpg", "webp"]
    ordered += [f for f in CONVERT_FORMATS if f not in ordered]
    return ordered


def human_extension_list(summary: SelectionSummary, limit: int = 4) -> str:
    parts = [f"{ext} ×{count}" for ext, count in sorted(summary.by_extension.items(), key=lambda kv: -kv[1])[:limit]]
    return ", ".join(parts) if parts else "no files"


def existing_archive_tools() -> dict[str, bool]:
    from nookfm.filesystem.archives import available_archive_tools

    return available_archive_tools()


def path_is_within(path: Path, parent: Path) -> bool:
    try:
        return os.path.commonpath([str(path.resolve()), str(parent.resolve())]) == str(parent.resolve())
    except (OSError, ValueError):
        return False
