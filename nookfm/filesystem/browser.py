"""Fast directory browsing, sorting, formatting, and recent-files integration."""

from __future__ import annotations

import os
import shutil
import stat
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import unquote, urlparse

from nookfm.core.rust_bridge import load_rust_core
from nookfm.filesystem.mime import MimeService
from nookfm.tasks.manager import TaskContext


@dataclass
class FileEntry:
    """Lightweight representation of a directory item."""

    name: str
    path: Path
    is_dir: bool
    is_symlink: bool
    is_hidden: bool
    size: int
    modified: float
    created: float
    mode: int
    mime_type: str
    category: str
    symlink_target: str = ""
    permissions_str: str = ""
    is_executable: bool = False


def format_size(num_bytes: int) -> str:
    if num_bytes < 0:
        return "—"
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    val = float(num_bytes)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def format_mode(mode: int) -> str:
    return stat.filemode(mode)


def format_timestamp(ts: float, fmt: str = "%Y-%m-%d %H:%M") -> str:
    try:
        return datetime.fromtimestamp(ts).strftime(fmt)
    except (OSError, ValueError, OverflowError):
        return "—"


def human_modified(ts: float) -> str:
    """Modified time the way a person reads it: Today 14:32, Yesterday, 12 Nov 14:32."""
    try:
        when = datetime.fromtimestamp(ts)
    except (OSError, ValueError, OverflowError):
        return "—"
    today = datetime.now().date()
    day = when.date()
    if day == today:
        return when.strftime("Today %H:%M")
    if (today - day).days == 1:
        return when.strftime("Yesterday %H:%M")
    if day.year == today.year:
        return when.strftime("%d %b %H:%M")
    return when.strftime("%d %b %Y")


_EXTRA_TYPE_LABELS = {
    "application/pdf": "PDF document",
    "application/zip": "ZIP archive",
    "application/gzip": "Compressed file",
    "application/x-tar": "TAR archive",
    "application/x-7z-compressed": "7-Zip archive",
    "application/x-rar": "RAR archive",
    "application/x-executable": "Program",
    "application/x-sharedlib": "Library",
    "application/x-shellscript": "Shell script",
    "application/json": "JSON file",
    "application/xml": "XML file",
    "application/msword": "Word document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word document",
    "application/vnd.oasis.opendocument.text": "Text document",
    "application/vnd.oasis.opendocument.spreadsheet": "Spreadsheet",
    "application/vnd.ms-excel": "Spreadsheet",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "Spreadsheet",
    "application/vnd.oasis.opendocument.presentation": "Presentation",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "Presentation",
}

_IMAGE_TYPE_LABELS = {
    "jpeg": "JPEG image",
    "png": "PNG image",
    "gif": "GIF image",
    "webp": "WebP image",
    "svg+xml": "SVG image",
    "bmp": "Bitmap image",
    "tiff": "TIFF image",
    "x-icon": "Icon",
    "vnd.microsoft.icon": "Icon",
    "heic": "HEIC image",
    "avif": "AVIF image",
}

_VIDEO_TYPE_LABELS = {
    "mp4": "MP4 video",
    "x-matroska": "MKV video",
    "webm": "WebM video",
    "quicktime": "QuickTime video",
    "x-msvideo": "AVI video",
}

_AUDIO_TYPE_LABELS = {
    "mpeg": "MP3 audio",
    "mp4": "M4A audio",
    "x-flac": "FLAC audio",
    "ogg": "OGG audio",
    "x-wav": "WAV audio",
    "opus": "Opus audio",
}


def human_file_type(entry: "FileEntry") -> str:
    """Type column in words (Folder, PNG image, PDF document) instead of raw MIME."""
    if entry.is_dir:
        return "Folder"
    mime = (entry.mime_type or "").split(";")[0].strip()
    if mime in _EXTRA_TYPE_LABELS:
        return _EXTRA_TYPE_LABELS[mime]
    if mime.startswith("image/"):
        return _IMAGE_TYPE_LABELS.get(mime.split("/", 1)[1], "Image")
    if mime.startswith("video/"):
        return _VIDEO_TYPE_LABELS.get(mime.split("/", 1)[1], "Video")
    if mime.startswith("audio/"):
        return _AUDIO_TYPE_LABELS.get(mime.split("/", 1)[1], "Audio")
    if mime.startswith("text/"):
        if mime in ("text/x-python", "text/x-c", "text/x-c++", "text/x-java", "text/x-shellscript"):
            return "Source code"
        return "Text file"
    suffix = entry.path.suffix.lstrip(".").upper()
    if suffix:
        return f"{suffix} file"
    return "File"



class DirectoryBrowser:
    """Scans directories safely using os.scandir without loading file contents."""

    def __init__(self, mime_service: MimeService) -> None:
        self._mime = mime_service

    def list_directory(
        self,
        directory: Path,
        *,
        show_hidden: bool = False,
        sort_by: str = "name",
        ascending: bool = True,
        folders_first: bool = True,
        follow_symlinks: bool = False,
        max_entries: Optional[int] = None,
    ) -> list[FileEntry]:
        rs = load_rust_core()
        if rs is not None:
            raw_entries = rs.scan_directory(
                str(directory),
                show_hidden=show_hidden,
                sort_by=sort_by,
                ascending=ascending,
                folders_first=folders_first,
                follow_symlinks=follow_symlinks,
                max_entries=max_entries,
            )
            return [
                FileEntry(
                    name=e.name,
                    path=Path(e.path),
                    is_dir=e.is_dir,
                    is_symlink=e.is_symlink,
                    is_hidden=e.is_hidden,
                    size=int(e.size),
                    modified=float(e.modified),
                    created=float(e.created),
                    mode=int(e.mode),
                    mime_type=e.mime_type,
                    category=e.category,
                    symlink_target=e.symlink_target,
                    permissions_str=e.permissions_str,
                    is_executable=bool(e.is_executable),
                )
                for e in raw_entries
            ]

        entries: list[FileEntry] = []
        with os.scandir(directory) as it:
            for dir_entry in it:
                name = dir_entry.name
                is_hidden = name.startswith(".")
                if not show_hidden and is_hidden:
                    continue
                entry = self._entry_from_scandir(dir_entry, follow_symlinks=follow_symlinks)
                if entry is not None:
                    entries.append(entry)
                if max_entries is not None and len(entries) >= max_entries:
                    break

        return self.sort_entries(
            entries,
            sort_by=sort_by,
            ascending=ascending,
            folders_first=folders_first,
        )

    def _entry_from_scandir(self, dir_entry: os.DirEntry[str], follow_symlinks: bool = False) -> Optional[FileEntry]:
        path = Path(dir_entry.path)
        try:
            is_symlink = dir_entry.is_symlink()
            st = dir_entry.stat(follow_symlinks=follow_symlinks or is_symlink)
        except OSError:
            try:
                st = dir_entry.stat(follow_symlinks=False)
                is_symlink = stat.S_ISLNK(st.st_mode)
            except OSError:
                return None

        is_dir = stat.S_ISDIR(st.st_mode)
        symlink_target = ""
        if is_symlink:
            try:
                symlink_target = os.readlink(path)
            except OSError:
                symlink_target = ""

        if is_dir:
            mime_type = "inode/directory"
            category = "folder"
        else:
            mime_type = self._mime.detect_mime(path, sniff_bytes=False)
            category = self._mime.category_for_mime(mime_type, path.suffix)

        is_exec = (not is_dir) and bool(st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
        return FileEntry(
            name=dir_entry.name,
            path=path,
            is_dir=is_dir,
            is_symlink=is_symlink,
            is_hidden=dir_entry.name.startswith("."),
            size=0 if is_dir else st.st_size,
            modified=st.st_mtime,
            created=getattr(st, "st_birthtime", st.st_ctime),
            mode=st.st_mode,
            mime_type=mime_type,
            category=category,
            symlink_target=symlink_target,
            permissions_str=stat.filemode(st.st_mode),
            is_executable=is_exec,
        )

    def stat_entry(self, path: Path, follow_symlinks: bool = False) -> Optional[FileEntry]:
        rs = load_rust_core()
        if rs is not None:
            e = rs.stat_entry(str(path), follow_symlinks=follow_symlinks)
            if e is None:
                return None
            return FileEntry(
                name=e.name,
                path=Path(e.path),
                is_dir=e.is_dir,
                is_symlink=e.is_symlink,
                is_hidden=e.is_hidden,
                size=int(e.size),
                modified=float(e.modified),
                created=float(e.created),
                mode=int(e.mode),
                mime_type=e.mime_type,
                category=e.category,
                symlink_target=e.symlink_target,
                permissions_str=e.permissions_str,
                is_executable=bool(e.is_executable),
            )
        try:
            lstat = path.lstat()
            is_symlink = stat.S_ISLNK(lstat.st_mode)
            st = path.stat() if (follow_symlinks or is_symlink) and path.exists() else lstat
        except OSError:
            return None
        is_dir = stat.S_ISDIR(st.st_mode)
        symlink_target = ""
        if is_symlink:
            try:
                symlink_target = os.readlink(path)
            except OSError:
                symlink_target = ""
        mime_type = "inode/directory" if is_dir else self._mime.detect_mime(path)
        category = "folder" if is_dir else self._mime.category_for_mime(mime_type, path.suffix)
        return FileEntry(
            name=path.name or str(path),
            path=path,
            is_dir=is_dir,
            is_symlink=is_symlink,
            is_hidden=path.name.startswith("."),
            size=0 if is_dir else st.st_size,
            modified=st.st_mtime,
            created=getattr(st, "st_birthtime", st.st_ctime),
            mode=st.st_mode,
            mime_type=mime_type,
            category=category,
            symlink_target=symlink_target,
            permissions_str=stat.filemode(st.st_mode),
            is_executable=(not is_dir) and bool(st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)),
        )

    @staticmethod
    def sort_entries(
        entries: list[FileEntry],
        *,
        sort_by: str = "name",
        ascending: bool = True,
        folders_first: bool = True,
    ) -> list[FileEntry]:
        def key_fn(item: FileEntry):
            if sort_by == "size":
                primary = item.size
            elif sort_by == "modified":
                primary = item.modified
            elif sort_by == "type":
                primary = (item.category, item.mime_type, item.name.lower())
            else:
                primary = item.name.lower()
            return primary

        if folders_first:
            dirs = sorted((e for e in entries if e.is_dir), key=key_fn, reverse=not ascending)
            files = sorted((e for e in entries if not e.is_dir), key=key_fn, reverse=not ascending)
            return dirs + files
        return sorted(entries, key=key_fn, reverse=not ascending)

    @staticmethod
    def calculate_folder_stats(
        folder: Path,
        ctx: Optional[TaskContext] = None,
        progress_cb: Optional[Callable[[int, int, int], None]] = None,
        *,
        max_entries: Optional[int] = None,
        max_seconds: Optional[float] = None,
    ) -> tuple[int, int, int]:
        """Return (total_bytes, file_count, dir_count) safely without following symlinks."""
        import time

        rs = load_rust_core()
        if rs is not None and ctx is None and progress_cb is None:
            total_b, files_c, dirs_c = rs.calculate_folder_stats(
                str(folder),
                max_entries=max_entries,
                max_seconds=max_seconds,
            )
            return int(total_b), int(files_c), int(dirs_c)

        total_bytes = 0
        file_count = 0
        dir_count = 0
        stack = [folder]
        visited = 0
        deadline = (time.monotonic() + max_seconds) if max_seconds is not None else None
        truncated = False
        while stack:
            if ctx is not None:
                ctx.wait_if_paused()
            if deadline is not None and time.monotonic() >= deadline:
                truncated = True
                break
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        if ctx is not None:
                            ctx.check_cancelled()
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                dir_count += 1
                                stack.append(Path(entry.path))
                            else:
                                file_count += 1
                                total_bytes += entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            continue
                        visited += 1
                        if max_entries is not None and visited >= max_entries:
                            truncated = True
                            break
                        if visited % 200 == 0 and progress_cb is not None:
                            progress_cb(total_bytes, file_count, dir_count)
            except OSError:
                continue
            if truncated:
                break
        if progress_cb is not None:
            progress_cb(total_bytes, file_count, dir_count)
        return total_bytes, file_count, dir_count

    @staticmethod
    def disk_usage(path: Path) -> tuple[int, int, int]:
        """Return (total, used, free) in bytes."""
        rs = load_rust_core()
        if rs is not None:
            try:
                total, used, avail = rs.disk_usage(str(path))
                return int(total), int(used), int(avail)
            except OSError:
                pass
        target = path if path.exists() else path.parent
        usage = shutil.disk_usage(target)
        return usage.total, usage.used, usage.free

    def list_recent_files(self, xbel_path: Path, limit: int = 80) -> list[FileEntry]:
        """Read standard XDG recently-used.xbel bookmarks cleanly."""
        if not xbel_path.is_file():
            return []
        try:
            tree = ET.parse(xbel_path)
            root = tree.getroot()
        except Exception:
            return []
        items: list[tuple[str, Path]] = []
        for bm in root.findall("bookmark"):
            href = bm.attrib.get("href", "")
            if not href.startswith("file://"):
                continue
            parsed = urlparse(href)
            local = Path(unquote(parsed.path))
            if local.exists():
                modified_str = bm.attrib.get("modified", "")
                items.append((modified_str, local))
        items.sort(key=lambda pair: pair[0], reverse=True)
        result: list[FileEntry] = []
        for _, path in items[:limit]:
            entry = self.stat_entry(path)
            if entry is not None:
                result.append(entry)
        return result
