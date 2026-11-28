"""Filesystem services for NookFM."""

from __future__ import annotations

from nookfm.filesystem.archives import (
    ArchiveMember,
    UnsafeArchiveError,
    available_archive_tools,
    create_archive,
    detect_archive_format,
    extract_archive,
    list_archive,
)
from nookfm.filesystem.browser import DirectoryBrowser, FileEntry, format_mode, format_size, format_timestamp
from nookfm.filesystem.clipboard import ClipboardPayload, ClipboardService
from nookfm.filesystem.mime import DesktopApp, MimeService
from nookfm.filesystem.mounts import MountDevice, MountService
from nookfm.filesystem.operations import ConflictAction, FileOperationsService
from nookfm.filesystem.permissions import PermissionInfo, apply_mode, read_permissions, set_executable
from nookfm.filesystem.trash import TrashService, TrashedItem

__all__ = [
    "ArchiveMember",
    "ClipboardPayload",
    "ClipboardService",
    "ConflictAction",
    "DesktopApp",
    "DirectoryBrowser",
    "FileEntry",
    "FileOperationsService",
    "MimeService",
    "MountDevice",
    "MountService",
    "PermissionInfo",
    "TrashService",
    "TrashedItem",
    "UnsafeArchiveError",
    "apply_mode",
    "available_archive_tools",
    "create_archive",
    "detect_archive_format",
    "extract_archive",
    "format_mode",
    "format_size",
    "format_timestamp",
    "list_archive",
    "read_permissions",
    "set_executable",
]
