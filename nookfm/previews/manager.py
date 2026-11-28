"""Modular side-view PreviewManager supporting built-in and plugin handlers."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Protocol

from nookfm.filesystem.archives import ArchiveMember, list_archive
from nookfm.filesystem.browser import DirectoryBrowser, FileEntry, format_size, format_timestamp
from nookfm.filesystem.permissions import read_permissions
from nookfm.previews.images import inspect_image
from nookfm.previews.pdf import inspect_pdf
from nookfm.previews.text import read_text_preview
from nookfm.previews.thumbnails import ThumbnailCache
from nookfm.previews.video import inspect_media

logger = logging.getLogger(__name__)


@dataclass
class PreviewData:
    path: Path
    kind: str  # "image", "gif", "video", "audio", "pdf", "text", "markdown", "archive", "folder", "binary", "plugin"
    title: str
    subtitle: str = ""
    thumbnail_path: Optional[Path] = None
    text_preview: str = ""
    text_truncated: bool = False
    is_markdown: bool = False
    duration_seconds: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    archive_members: list[ArchiveMember] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class PreviewHandler(Protocol):
    handler_id: str

    def can_preview(self, entry: FileEntry) -> bool:
        ...

    def build_preview(self, entry: FileEntry) -> PreviewData:
        ...


class PreviewManager:
    """Dispatches side-view previews safely without executing files."""

    def __init__(self, browser: DirectoryBrowser, thumbnails: ThumbnailCache, config: Any = None) -> None:
        self._browser = browser
        self._thumbnails = thumbnails
        self._config = config
        self._plugin_handlers: list[PreviewHandler] = []

    def _setting(self, key: str, default: bool = True) -> bool:
        if self._config is None:
            return default
        return bool(self._config.get(key, default))

    def register_handler(self, handler: PreviewHandler) -> None:
        self._plugin_handlers.append(handler)

    def build_preview(self, entry: FileEntry, *, generate_thumb: bool = True) -> PreviewData:
        for handler in self._plugin_handlers:
            try:
                if handler.can_preview(entry):
                    return handler.build_preview(entry)
            except Exception:
                logger.exception("Plugin preview handler '%s' failed", getattr(handler, "handler_id", "?"))

        meta: dict[str, Any] = {
            "Name": entry.name,
            "Type": entry.mime_type,
            "Location": str(entry.path.parent),
            "Modified": format_timestamp(entry.modified),
            "Created": format_timestamp(entry.created),
            "Permissions": entry.permissions_str,
        }
        try:
            perm = read_permissions(entry.path)
            meta["Owner"] = f"{perm.owner}:{perm.group}"
            meta["Octal"] = perm.octal_str
        except OSError:
            pass
        if entry.is_symlink:
            meta["Symlink Target"] = entry.symlink_target or "(broken)"

        if entry.is_dir:
            item_count = 0
            try:
                with entry.path.open("rb") if False else __import__("os").scandir(entry.path) as it:
                    for _ in it:
                        item_count += 1
            except OSError:
                item_count = 0
            meta["Direct Items"] = item_count
            if self._setting("appearance.repo_cards", True):
                from nookfm.git.status import summarize_repo

                summary = summarize_repo(entry.path)
                if summary is not None:
                    meta["Repository"] = str(summary.root)
                    meta["Branch"] = summary.branch or "no commits"
                    meta["Uncommitted"] = summary.badge
                    if summary.tracking:
                        meta["Upstream"] = summary.tracking
                    return PreviewData(
                        path=entry.path,
                        kind="repo",
                        title=entry.name,
                        subtitle=f"{summary.branch or 'no commits'} · {summary.badge}",
                        metadata=meta,
                    )
            return PreviewData(
                path=entry.path,
                kind="folder",
                title=entry.name,
                subtitle=f"Folder · {item_count} direct items",
                metadata=meta,
            )

        meta["Size"] = f"{format_size(entry.size)} ({entry.size:,} bytes)"
        meta["Extension"] = entry.path.suffix.lower() or "None"

        if entry.category == "image":
            img_info = inspect_image(entry.path)
            if "width" in img_info and "height" in img_info:
                meta["Dimensions"] = f"{img_info['width']} × {img_info['height']}"
            if "format" in img_info:
                meta["Image Format"] = img_info["format"]
            is_gif = entry.path.suffix.lower() == ".gif" or img_info.get("animated_hint")
            thumb = entry.path if entry.size <= 15 * 1024 * 1024 else None
            if thumb is None and generate_thumb:
                thumb = self._thumbnails.generate_thumbnail(entry.path, "image", 320)
            return PreviewData(
                path=entry.path,
                kind="gif" if is_gif else "image",
                title=entry.name,
                subtitle=meta.get("Dimensions", entry.mime_type),
                thumbnail_path=thumb,
                metadata=meta,
            )

        if entry.category == "video":
            vinfo = inspect_media(entry.path)
            if "width" in vinfo and "height" in vinfo:
                meta["Dimensions"] = f"{vinfo['width']} × {vinfo['height']}"
            if "duration" in vinfo:
                meta["Duration"] = vinfo["duration"]
            if "video_codec" in vinfo:
                meta["Video Codec"] = vinfo["video_codec"]
            if "audio_codec" in vinfo:
                meta["Audio Codec"] = vinfo["audio_codec"]
            if "fps" in vinfo:
                meta["Frame Rate"] = f"{vinfo['fps']} fps"
            thumb = self._thumbnails.generate_thumbnail(entry.path, "video", 320) if generate_thumb else None
            notes = [vinfo["note"]] if "note" in vinfo else []
            return PreviewData(
                path=entry.path,
                kind="video",
                title=entry.name,
                subtitle=f"{meta.get('Duration', '')} · {meta.get('Dimensions', entry.mime_type)}".strip(" ·"),
                thumbnail_path=thumb,
                duration_seconds=float(vinfo.get("duration_seconds", 0.0) or 0.0),
                metadata=meta,
                notes=notes,
            )

        if entry.category == "audio":
            ainfo = inspect_media(entry.path)
            for src_k, dst_k in (
                ("duration", "Duration"),
                ("audio_codec", "Codec"),
                ("bitrate_kbps", "Bitrate"),
                ("sample_rate", "Sample Rate"),
                ("title", "Title"),
                ("artist", "Artist"),
                ("album", "Album"),
            ):
                if src_k in ainfo:
                    val = f"{ainfo[src_k]} kbps" if src_k == "bitrate_kbps" else ainfo[src_k]
                    meta[dst_k] = val
            thumb = self._thumbnails.extract_audio_cover(entry.path, 240) if generate_thumb else None
            notes = [ainfo["note"]] if "note" in ainfo else []
            return PreviewData(
                path=entry.path,
                kind="audio",
                title=ainfo.get("title") or entry.name,
                subtitle=ainfo.get("artist") or meta.get("Duration") or entry.mime_type,
                thumbnail_path=thumb,
                duration_seconds=float(ainfo.get("duration_seconds", 0.0) or 0.0),
                metadata=meta,
                notes=notes,
            )

        if entry.category == "pdf":
            pinfo = inspect_pdf(entry.path)
            for src_k, dst_k in (("pages", "Pages"), ("page_size", "Page Size"), ("title", "Title"), ("author", "Author")):
                if src_k in pinfo:
                    meta[dst_k] = pinfo[src_k]
            thumb = self._thumbnails.generate_thumbnail(entry.path, "pdf", 320) if generate_thumb else None
            notes = [pinfo["note"]] if "note" in pinfo else []
            return PreviewData(
                path=entry.path,
                kind="pdf",
                title=entry.name,
                subtitle=f"PDF · {pinfo['pages']} pages" if "pages" in pinfo else "PDF Document",
                thumbnail_path=thumb,
                metadata=meta,
                notes=notes,
            )

        if entry.category == "archive":
            members: list[ArchiveMember] = []
            notes: list[str] = []
            try:
                members = list_archive(entry.path)[:200]
                meta["Entries Listed"] = len(members)
            except Exception as exc:
                notes.append(str(exc))
            return PreviewData(
                path=entry.path,
                kind="archive",
                title=entry.name,
                subtitle=f"Archive · {format_size(entry.size)}",
                metadata=meta,
                archive_members=members,
                notes=notes,
            )

        if entry.category != "folder":
            from nookfm.previews.cards import is_link_file, read_link

            if is_link_file(entry.path) and self._setting("appearance.link_cards", True):
                info = read_link(entry.path)
                if info is not None:
                    meta["URL"] = info.url
                    meta["Host"] = info.host or "-"
                    meta["Target"] = info.target
                    return PreviewData(
                        path=entry.path,
                        kind="link",
                        title=info.label,
                        subtitle=f"{info.host} · {info.target}" if info.host else info.url,
                        metadata=meta,
                    )

        if entry.category == "text":
            text, truncated, is_bin = read_text_preview(entry.path)
            if not is_bin:
                is_md = entry.path.suffix.lower() in (".md", ".markdown")
                return PreviewData(
                    path=entry.path,
                    kind="markdown" if is_md else "text",
                    title=entry.name,
                    subtitle=f"{entry.mime_type} · {format_size(entry.size)}",
                    text_preview=text,
                    text_truncated=truncated,
                    is_markdown=is_md,
                    metadata=meta,
                )

        return PreviewData(
            path=entry.path,
            kind="binary",
            title=entry.name,
            subtitle=f"{entry.mime_type} · {format_size(entry.size)}",
            metadata=meta,
        )
