"""Center file area: custom model, delegate, lazy thumbnails, and all 6 view modes."""

from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QFont,
    QColor,
    QDrag,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.design.components import NiceEmptyState
from nookfm.filesystem.browser import FileEntry, format_size, format_timestamp, human_file_type, human_modified
from nookfm.filesystem.trash import TrashedItem
from nookfm.ui.glyphs import glyph
from nookfm.ui.dnd import (
    can_drop_onto_directory,
    can_spring_hover_directory,
    create_spring_hover_controller_qt,
    extract_local_paths_from_mime,
    make_uri_mime_data,
    resolve_drop_operation,
)
from nookfm.ui.cards import cards_supported, link_card_pixmap, repo_card_pixmap
from nookfm.ui.icons import action_icon, category_icon
from nookfm.ui import name_display as ND
from nookfm.ui.layouts import should_hover_select
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit

_SpringHoverController = create_spring_hover_controller_qt()

ROLE_ENTRY = Qt.ItemDataRole.UserRole + 1
ROLE_PATH = Qt.ItemDataRole.UserRole + 2


class FileTableModel(QAbstractTableModel):
    """Lightweight model backing Grid, Detailed, Compact, and Gallery views."""

    app_icon_ready = Signal(str)  # a background icon extraction finished
    repo_card_ready = Signal(str)  # a repository card finished reading its branch

    COLUMNS = ["Name", "Size", "Type", "Modified", "Permissions", "Git", "Tags"]
    GIT_COLUMN = 5
    TAGS_COLUMN = 6
    GIT_COLORS = {
        "M": "#e0b341",
        "A": "#4ade80",
        "D": "#f87171",
        "R": "#c084fc",
        "C": "#c084fc",
        "U": "#fb7185",
        "T": "#e0b341",
        "?": "#7dd3fc",
    }
    MAX_MODEL_THUMBS = 400
    MAX_INFLIGHT_THUMBS = 16
    _thumb_ready_sig = Signal(str)
    rename_committed = Signal(str, str)  # old path, new path
    rename_failed = Signal(str)

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self._entries: list[FileEntry] = []
        self._rows: list[object] = []
        self._group_by: str = ""
        self._entry_path_set: set[str] = set()
        self._thumb_cache: OrderedDict[str, QIcon] = OrderedDict()
        self._pending_thumbs: set[str] = set()
        self._thumb_queue: OrderedDict[str, tuple[FileEntry, int]] = OrderedDict()
        self._no_thumb_known: set[str] = set()
        self._accent = "#38bdf8"
        self._is_dark = True
        self._show_extensions = True
        self._date_format = "%Y-%m-%d %H:%M"
        self._thumb_size = 96
        self._card_size = int(core.config.get("appearance.icon_size", 56))
        self._gen_thumbs = True
        self._thumb_ready_sig.connect(self.notify_thumbnail_ready)
        self._git_files: dict[str, object] = {}
        self.destroyed.connect(lambda *_: mark_destroyed(self))

    def set_theme_hints(self, accent: str, is_dark: bool, show_extensions: bool) -> None:
        self._accent = accent
        self._is_dark = is_dark
        self._show_extensions = show_extensions
        self._date_format = str(self._core.config.get("general.date_format", "%Y-%m-%d %H:%M"))
        self._thumb_size = int(self._core.config.get("appearance.thumbnail_size", 96))
        self._gen_thumbs = bool(self._core.config.get("files.generate_thumbnails", True))
        self._thumb_cache.clear()
        self._thumb_queue.clear()
        self._no_thumb_known.clear()
        self.layoutChanged.emit()

    def set_entries(self, entries: list[FileEntry]) -> None:
        self.beginResetModel()
        self._entries = entries
        self._rebuild_rows()
        self._entry_path_set = {str(e.path) for e in entries}
        self._thumb_cache.clear()
        self._pending_thumbs.clear()
        self._thumb_queue.clear()
        self._no_thumb_known.clear()
        self._date_format = str(self._core.config.get("general.date_format", "%Y-%m-%d %H:%M"))
        self._thumb_size = int(self._core.config.get("appearance.thumbnail_size", 96))
        self._gen_thumbs = bool(self._core.config.get("files.generate_thumbnails", True))
        self.endResetModel()

    def set_git_status(self, files: dict[str, object]) -> None:
        """Attach per-file git codes; empty mapping clears every badge."""
        self._git_files = dict(files or {})
        if self._rows:
            top = self.index(0, self.GIT_COLUMN)
            bottom = self.index(len(self._rows) - 1, self.GIT_COLUMN)
            self.dataChanged.emit(top, bottom, [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.ToolTipRole])

    def git_status_for(self, entry: FileEntry):
        return self._git_files.get(str(entry.path))

    def entries(self) -> list[FileEntry]:
        return self._entries

    def group_by(self) -> str:
        return self._group_by

    def set_group_by(self, key: str) -> None:
        """Group the detailed list under headers: none, type, date, size or name."""
        key = key if key in ("type", "date", "size", "name") else ""
        if key == self._group_by:
            return
        self.beginResetModel()
        self._group_by = key
        self._rebuild_rows()
        self.endResetModel()

    def _group_key_for(self, entry: FileEntry) -> str:
        import time as _time

        if self._group_by == "type":
            if entry.is_dir:
                return "Folders"
            return {
                "image": "Images",
                "video": "Videos",
                "audio": "Audio",
                "pdf": "Documents",
                "document": "Documents",
                "archive": "Archives",
                "code": "Code",
            }.get(entry.category, "Other")
        if self._group_by == "size":
            if entry.is_dir:
                return "Folders"
            if entry.size == 0:
                return "Empty"
            mb = entry.size / (1024 * 1024)
            if mb < 1:
                return "Under 1 MB"
            if mb < 10:
                return "1 to 10 MB"
            if mb < 100:
                return "10 to 100 MB"
            return "Over 100 MB"
        if self._group_by == "date":
            age_days = (_time.time() - entry.modified) / 86400
            if age_days < 1:
                return "Today"
            if age_days < 2:
                return "Yesterday"
            if age_days < 7:
                return "This week"
            if age_days < 31:
                return "This month"
            if age_days < 365:
                return "This year"
            return "Older"
        if self._group_by == "name":
            first = entry.name[:1].upper()
            return first if first.isalpha() else "#"
        return ""

    def _rebuild_rows(self) -> None:
        if not self._group_by:
            self._rows = list(self._entries)
            return
        buckets: dict[str, list[FileEntry]] = {}
        for entry in self._entries:
            buckets.setdefault(self._group_key_for(entry), []).append(entry)
        orders = {
            "date": ["Today", "Yesterday", "This week", "This month", "This year", "Older"],
            "size": ["Folders", "Empty", "Under 1 MB", "1 to 10 MB", "10 to 100 MB", "Over 100 MB"],
            "type": ["Folders", "Images", "Videos", "Audio", "Documents", "Archives", "Code", "Other"],
        }
        order = orders.get(self._group_by, sorted(buckets.keys()))
        rows: list[object] = []
        for label in order:
            items = buckets.get(label)
            if not items:
                continue
            rows.append(label)
            rows.extend(items)
        self._rows = rows

    def row_for_path(self, path_str: str) -> int:
        for row, item in enumerate(self._rows):
            if isinstance(item, FileEntry) and str(item.path) == path_str:
                return row
        return -1

    def is_group_header(self, row: int) -> bool:
        return 0 <= row < len(self._rows) and isinstance(self._rows[row], str)

    def entry_at(self, row: int) -> Optional[FileEntry]:
        if 0 <= row < len(self._rows):
            item = self._rows[row]
            if isinstance(item, FileEntry):
                return item
        return None

    def setData(self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole) -> bool:  # noqa: N802
        """Inline rename: the view's editor commits here, the rename runs just after."""
        if role != Qt.ItemDataRole.EditRole or not index.isValid() or index.column() != 0:
            return False
        entry = self.entry_at(index.row())
        if entry is None:
            return False
        new_name = str(value).strip()
        if not new_name or new_name == entry.name:
            return False
        # Let Qt close the editor before the model resets, otherwise the view
        # can end up painting a half-committed row.
        QTimer.singleShot(0, lambda e=entry, n=new_name: self._commit_rename(e, n))
        return True

    def _commit_rename(self, entry: FileEntry, new_name: str) -> None:
        try:
            old_path = entry.path
            new_path = self._core.operations.rename(entry.path, new_name)
            from nookfm.filesystem import tags as tags_mod
            tags_mod.follow_move(old_path, new_path, self._core.config)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user as a toast
            self.rename_failed.emit(str(exc))
            return
        self.rename_committed.emit(str(entry.path), str(new_path))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def tags_for(self, entry: FileEntry) -> str:
        """Tag text for the Tags column, star first; empty when tagging is off."""
        if not bool(self._core.config.get("files.tags_enabled", True)):
            return ""
        from nookfm.filesystem import tags as tags_mod

        tags = tags_mod.get_tags_fast(entry.path, self._core.config)
        if not tags:
            return ""
        if tags_mod.STAR_TAG in tags:
            tags = [tags_mod.STAR_TAG] + [t for t in tags if t != tags_mod.STAR_TAG]
        return ", ".join(tags)

    def _display_name(self, entry: FileEntry) -> str:
        if entry.is_dir or self._show_extensions:
            return entry.name
        return entry.path.stem or entry.name

    def set_card_size(self, px: int) -> None:
        """Cards are painted at the grid icon size, so they stay crisp at any zoom."""
        px = int(px)
        if px == self._card_size:
            return
        self._card_size = px
        for key in [k for k in self._thumb_cache if k.startswith("card::")]:
            self._thumb_cache.pop(key, None)
        if self._rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, 0),
                                  [Qt.ItemDataRole.DecorationRole])

    def _cache_thumb_icon(self, key: str, icon: QIcon) -> None:
        self._thumb_cache[key] = icon
        self._thumb_cache.move_to_end(key)
        while len(self._thumb_cache) > self.MAX_MODEL_THUMBS:
            self._thumb_cache.popitem(last=False)

    def _wants_app_icon(self, path: Path) -> bool:
        if not bool(self._core.config.get("icons.app_icons", True)):
            return False
        name = path.name.lower()
        suffix = path.suffix.lower()
        return (
            suffix == ".desktop"
            or name.endswith(".appimage")
            or suffix in (".exe", ".dll", ".msi", ".lnk", ".ico")
        )

    def _schedule_app_icon(self, path: Path) -> None:
        """Extract a program icon off the UI thread, then tell the view."""
        key = str(path)
        pending = getattr(self, "_app_icon_pending", None)
        if pending is None:
            pending = self._app_icon_pending = set()
        if key in pending:
            return
        pending.add(key)

        def _work() -> None:
            from nookfm.filesystem import app_icons

            try:
                app_icons.icon_for_path(path)
            finally:
                pending.discard(key)
                self.app_icon_ready.emit(key)

        try:
            from nookfm.ui.qt_safety import is_qt_valid

            if is_qt_valid(self):
                from PySide6.QtCore import QThreadPool

                QThreadPool.globalInstance().start(_work)
        except Exception:
            _work()

    def _icon_for(self, entry: FileEntry) -> QIcon:
        key = str(entry.path)
        if self._wants_app_icon(entry.path):
            from nookfm.filesystem import app_icons

            cached = app_icons._existing_cached(entry.path)
            if cached is not None:
                program_icon = QIcon(str(cached))
                if not program_icon.isNull():
                    return program_icon
            self._schedule_app_icon(entry.path)
        if bool(self._core.config.get("icons.use_custom_icons", True)):
            from nookfm.filesystem.custom_icons import get_custom_icon

            custom = get_custom_icon(entry.path, self._core.config, blocking=False)
            if custom is not None:
                icon = QIcon(str(custom))
                if not icon.isNull():
                    return icon
        card = self._card_icon(entry)
        if card is not None:
            return card

        cached_icon = self._thumb_cache.get(key)
        if cached_icon is not None:
            self._thumb_cache.move_to_end(key)
            return cached_icon

        if (
            self._gen_thumbs
            and entry.category in ("image", "video", "pdf", "audio")
            and key not in self._no_thumb_known
        ):
            cached = self._core.thumbnails.get_cached(entry.path, self._thumb_size)
            if cached is not None:
                pix = QPixmap(str(cached))
                if not pix.isNull():
                    icon = QIcon(pix)
                    self._cache_thumb_icon(key, icon)
                    return icon
                self._no_thumb_known.add(key)
            elif key not in self._pending_thumbs:
                if len(self._pending_thumbs) < self.MAX_INFLIGHT_THUMBS:
                    self._pending_thumbs.add(key)
                    self._request_lazy_thumbnail(entry, self._thumb_size)
                elif key not in self._thumb_queue:
                    self._thumb_queue[key] = (entry, self._thumb_size)

        return category_icon(entry.category, self._accent, self._is_dark, 64)

    # ---- link and repo cards ---------------------------------------
    def _card_icon(self, entry: FileEntry) -> Optional[QIcon]:
        """A card for a shortcut file or a git folder, when cards are on and big enough."""
        if not cards_supported(self._card_size):
            return None
        key = f"card::{self._card_size}::{entry.path}"
        cached = self._thumb_cache.get(key)
        if cached is not None:
            self._thumb_cache.move_to_end(key)
            return cached
        if entry.is_dir:
            if not bool(self._core.config.get("appearance.repo_cards", True)):
                return None
            from nookfm.git.status import cached_repo_summary, is_git_repo_dir

            if not is_git_repo_dir(entry.path):
                return None
            summary = cached_repo_summary(entry.path)
            if summary is None:
                self._schedule_repo_summary(entry.path)
                return None
            pix = repo_card_pixmap(
                summary,
                self._card_size,
                self._accent,
                self._is_dark,
                show_changes=bool(self._core.config.get("appearance.repo_card_changes", True)),
            )
        else:
            if not bool(self._core.config.get("appearance.link_cards", True)):
                return None
            from nookfm.previews.cards import is_link_file, read_link

            if not is_link_file(entry.path):
                return None
            info = read_link(entry.path)
            if info is None:
                return None
            pix = link_card_pixmap(info, self._card_size, self._accent, self._is_dark)
        if pix.isNull():
            return None
        icon = QIcon(pix)
        self._cache_thumb_icon(key, icon)
        return icon

    def _schedule_repo_summary(self, path: Path) -> None:
        """Read a repo's branch off the UI thread, then repaint that tile."""
        key = str(path)
        pending = getattr(self, "_repo_pending", None)
        if pending is None:
            pending = self._repo_pending = set()
        if key in pending:
            return
        pending.add(key)

        def _work() -> None:
            from nookfm.git.status import summarize_repo

            try:
                summarize_repo(path)
            except Exception:
                pass
            finally:
                pending.discard(key)
                if is_qt_valid(self):
                    safe_emit(self, self.repo_card_ready, key)

        try:
            if is_qt_valid(self):
                from PySide6.QtCore import QThreadPool

                QThreadPool.globalInstance().start(_work)
            else:
                _work()
        except Exception:
            _work()

    def _drain_thumb_queue(self) -> None:
        while self._thumb_queue and len(self._pending_thumbs) < self.MAX_INFLIGHT_THUMBS:
            key, (entry, size_px) = self._thumb_queue.popitem(last=False)
            if key not in self._entry_path_set or key in self._no_thumb_known or key in self._pending_thumbs:
                continue
            self._pending_thumbs.add(key)
            self._request_lazy_thumbnail(entry, size_px)

    def _request_lazy_thumbnail(self, entry: FileEntry, size_px: int) -> None:
        def _run(_ctx):
            if not is_qt_valid(self):
                return None
            return self._core.thumbnails.generate_thumbnail(entry.path, entry.category, size_px)

        def _done(_rec, result):
            if is_qt_valid(self):
                safe_emit(self, self._thumb_ready_sig, str(entry.path) if result is not None else f"MISS:{entry.path}")

        self._core.tasks.submit(
            operation="Thumbnail",
            title=f"Thumb {entry.name}",
            fn=_run,
            source=str(entry.path),
            category="inspect",
            persist=False,
            retryable=False,
            on_done=_done,
        )

    def notify_thumbnail_ready(self, path_str: str) -> None:
        if path_str.startswith("MISS:"):
            real = path_str[5:]
            self._pending_thumbs.discard(real)
            self._no_thumb_known.add(real)
            self._drain_thumb_queue()
            return
        self._pending_thumbs.discard(path_str)
        self._no_thumb_known.discard(path_str)
        row = self.row_for_path(path_str)
        if row >= 0:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])
        self._drain_thumb_queue()

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._rows)):
            return None
        entry = self._rows[row]
        col = index.column()

        if isinstance(entry, str):
            if role == Qt.ItemDataRole.DisplayRole and col == 0:
                return entry
            if role == Qt.ItemDataRole.FontRole:
                font = QFont()
                font.setBold(True)
                return font
            return None

        if role == ROLE_ENTRY:
            return entry
        if role == ROLE_PATH:
            return str(entry.path)

        if role == Qt.ItemDataRole.EditRole:
            return entry.name if col == 0 else None

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return self._display_name(entry)
            if col == 1:
                return "—" if entry.is_dir else format_size(entry.size)
            if col == 2:
                return human_file_type(entry)
            if col == 3:
                return human_modified(entry.modified)
            if col == 4:
                return entry.permissions_str
            if col == self.GIT_COLUMN:
                st = self.git_status_for(entry)
                return getattr(st, "code", "") if st is not None else ""
            if col == self.TAGS_COLUMN:
                return self.tags_for(entry)
        elif role == Qt.ItemDataRole.DecorationRole and col == 0:
            return self._icon_for(entry)
        elif role == Qt.ItemDataRole.ForegroundRole and col == self.GIT_COLUMN:
            st = self.git_status_for(entry)
            if st is not None:
                return QColor(self.GIT_COLORS.get(getattr(st, "code", ""), "#94a3b8"))
        elif role == Qt.ItemDataRole.ToolTipRole:
            base = f"{entry.name}\n{entry.mime_type}\n{format_size(entry.size) if not entry.is_dir else 'Folder'}"
            tags = self.tags_for(entry)
            if tags:
                base += f"\nTags: {tags}"
            st = self.git_status_for(entry)
            if st is not None:
                base += f"\nGit: {getattr(st, 'label', 'changed')}"
            return base
        elif role == Qt.ItemDataRole.TextAlignmentRole and col == 1:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def supportedDragActions(self) -> Qt.DropAction:
        return Qt.DropAction.CopyAction | Qt.DropAction.MoveAction | Qt.DropAction.LinkAction

    def supportedDropActions(self) -> Qt.DropAction:
        return Qt.DropAction.CopyAction | Qt.DropAction.MoveAction | Qt.DropAction.LinkAction

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        base = super().flags(index)
        if index.isValid() and self.is_group_header(index.row()):
            return Qt.ItemFlag.ItemIsEnabled
        if index.isValid():
            out = base | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled
            if index.column() == 0:
                out |= Qt.ItemFlag.ItemIsEditable
            return out
        return base | Qt.ItemFlag.ItemIsDropEnabled

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list"]

    def mimeData(self, indexes: list[QModelIndex]):
        seen: set[str] = set()
        paths: list[Path] = []
        for idx in indexes:
            p = self.data(idx, ROLE_PATH)
            if p and p not in seen:
                seen.add(p)
                paths.append(Path(p))
        return make_uri_mime_data(paths)


class GridCardDelegate(QStyledItemDelegate):
    """Custom painted nice-l card delegate for Grid view with cached theme tokens & drop highlight."""

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._icon_size = 56
        self._label_lines = 2
        self._name_mode = "expand"
        self._drop_hover_path: Optional[Path] = None
        self._tokens = core.themes.current_tokens()

    def refresh_tokens(self) -> None:
        self._tokens = self._core.themes.current_tokens()

    def set_drop_hover_path(self, path: Optional[Path]) -> None:
        self._drop_hover_path = path

    def set_metrics(self, icon_size: int, label_mode: str, name_mode: str = "expand") -> None:
        self._icon_size = icon_size
        self._name_mode = name_mode
        self._label_lines = 1 if label_mode == "single_line" else 2
        if name_mode == "wrap":
            self._label_lines = 3

    def updateEditorGeometry(self, editor, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        """Put the inline rename box where the card's label sits, not over the icon."""
        rect = option.rect.adjusted(3, 3, -3, -3)
        label_top = rect.y() + 8 + self._icon_size + 4
        height = max(20, rect.bottom() - label_top)
        editor.setGeometry(rect.x() + 4, label_top, max(60, rect.width() - 8), height)

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        w = max(88, self._icon_size + 42)
        h = self._icon_size + (32 if self._label_lines == 1 else 44 if self._label_lines == 2 else 58)
        return QSize(w, h)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        tokens = self._tokens
        c = tokens.colors
        entry: Optional[FileEntry] = index.data(ROLE_ENTRY)
        if entry is None:
            return super().paint(painter, option, index)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = option.rect.adjusted(3, 3, -3, -3)
        selected = bool(option.state & option.state.State_Selected)
        hovered = bool(option.state & option.state.State_MouseOver)
        is_drop_target = self._drop_hover_path is not None and entry.is_dir and entry.path == self._drop_hover_path

        if is_drop_target:
            painter.setPen(QPen(QColor(c.accent), 2.0))
            painter.setBrush(QColor(c.accent_subtle))
            painter.drawRoundedRect(rect, tokens.radii.lg, tokens.radii.lg)
        elif selected:
            painter.setPen(QPen(QColor(c.accent), 1.4))
            painter.setBrush(QColor(c.bg_selected))
            painter.drawRoundedRect(rect, tokens.radii.lg, tokens.radii.lg)
        elif hovered:
            painter.setPen(QPen(QColor(c.border_subtle), 1.0))
            painter.setBrush(QColor(c.bg_hover))
            painter.drawRoundedRect(rect, tokens.radii.lg, tokens.radii.lg)

        # Icon / thumbnail centered in upper region
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        icon_rect = QRect(
            rect.x() + (rect.width() - self._icon_size) // 2,
            rect.y() + 8,
            self._icon_size,
            self._icon_size,
        )
        if isinstance(icon, QIcon):
            icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)

        # Symlink or drop indicator
        if entry.is_symlink:
            painter.setPen(QColor(c.accent))
            painter.drawText(icon_rect.adjusted(0, 0, -2, -2), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, "↗")

        # Label below icon
        text_rect = QRect(rect.x() + 6, icon_rect.bottom() + 4, rect.width() - 12, rect.bottom() - icon_rect.bottom() - 6)
        painter.setPen(QColor(c.text_primary))
        fm = option.fontMetrics
        label = str(index.data(Qt.ItemDataRole.DisplayRole) or entry.name)
        lines = ND.wrap_name_lines(fm, label, text_rect.width(), self._label_lines)
        line_h = fm.lineSpacing()
        for i, line in enumerate(lines):
            line_rect = QRect(text_rect.x(), text_rect.y() + i * line_h, text_rect.width(), line_h)
            painter.drawText(line_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), line)

        painter.restore()


class FileAreaWidget(QWidget):
    """Multi-mode center file browser supporting all 6 views, Trash mode, and Search mode."""

    selection_changed = Signal(list)  # list[FileEntry]
    entry_activated = Signal(object)  # FileEntry
    navigate_requested = Signal(Path)
    context_menu_requested = Signal(QPoint, list)  # global_pos, list[FileEntry]
    sort_requested = Signal(str, bool)
    files_dropped = Signal(list, Path, str)  # sources, target_dir, operation ('copy'|'move'|'symlink')
    trash_restore_requested = Signal(list)
    trash_delete_requested = Signal(list)
    trash_empty_requested = Signal()
    pane_interacted = Signal()
    rename_committed = Signal(str, str)  # old path, new path
    rename_failed = Signal(str)

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self._current_dir: Path = Path.home()
        self._context_dir_override: Optional[Path] = None
        self._view_mode: str = str(core.config.get("files.default_view", "grid"))
        self._special_mode: str = ""  # "", "trash", "recent", "search"
        self._all_entries: list[FileEntry] = []
        self._filter_text: str = ""
        self._trash_items: list[TrashedItem] = []

        self._hover_epoch = 0
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._commit_hover_selection)
        self._hover_target: tuple[int, Optional[QWidget], object] = (0, None, None)
        self._drop_hover_path: Optional[Path] = None
        self._spring_hover = _SpringHoverController(
            self,
            lambda: int(self._core.config.get("files.spring_loaded_delay_ms", 650)),
            self._on_spring_hover_folder,
        )
        self.destroyed.connect(self.cleanup)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Trash banner (shown only in Trash view)
        self._trash_banner = QFrame()
        self._trash_banner.setObjectName("ToolbarFrame")
        tb_lay = QHBoxLayout(self._trash_banner)
        tb_lay.setContentsMargins(10, 6, 10, 6)
        self._trash_info = QLabel("Trash")
        btn_restore = QPushButton("Restore Selected")
        btn_restore.clicked.connect(self._emit_trash_restore)
        btn_del_perm = QPushButton("Delete Permanently")
        btn_empty = QPushButton("Empty Trash")
        btn_del_perm.clicked.connect(self._emit_trash_delete)
        btn_empty.clicked.connect(self.trash_empty_requested.emit)
        tb_lay.addWidget(self._trash_info, 1)
        tb_lay.addWidget(btn_restore)
        tb_lay.addWidget(btn_del_perm)
        tb_lay.addWidget(btn_empty)
        self._trash_banner.hide()
        layout.addWidget(self._trash_banner)

        self.model = FileTableModel(core, self)
        self.model.app_icon_ready.connect(self._on_app_icon_ready)
        self.model.repo_card_ready.connect(self._on_repo_card_ready)
        self.model.rename_committed.connect(self.rename_committed.emit)
        self.model.rename_failed.connect(self.rename_failed.emit)
        # Quick filter: narrow the current view without running a search.
        self._filter_row = QFrame(self)
        self._filter_row.setObjectName("ToolbarFrame")
        fr_lay = QHBoxLayout(self._filter_row)
        fr_lay.setContentsMargins(8, 4, 8, 4)
        fr_lay.setSpacing(6)
        self._filter_edit = QLineEdit(self._filter_row)
        self._filter_edit.setPlaceholderText("Filter this folder by name (Esc clears)")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.textChanged.connect(self._on_filter_text_changed)
        self._filter_count = QLabel("")
        self._filter_count.setObjectName("MutedLabel")
        fr_lay.addWidget(self._filter_edit, 1)
        fr_lay.addWidget(self._filter_count)
        self._filter_row.hide()

        self._stack = QStackedWidget()
        layout.addWidget(self._filter_row)
        layout.addWidget(self._stack, 1)

        # 1. Grid View
        self._grid_view = _DraggableListView()
        self._grid_view.setObjectName("FileGrid")
        self._grid_view.setViewMode(QListView.ViewMode.IconMode)
        self._grid_view.setResizeMode(QListView.ResizeMode.Adjust)
        self._grid_view.setMovement(QListView.Movement.Static)
        self._grid_view.setWordWrap(True)
        self._grid_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._grid_view.setUniformItemSizes(True)
        self._grid_view.setMouseTracking(True)
        self._grid_delegate = GridCardDelegate(core, self._grid_view)
        self._grid_view.setItemDelegate(self._grid_delegate)
        self._grid_view.setModel(self.model)
        self._configure_dnd(self._grid_view)

        # 2. Detailed View
        self._detail_view = _DraggableTreeView()
        self._detail_view.setObjectName("FileList")
        self._detail_view.setRootIsDecorated(False)
        self._detail_view.setAlternatingRowColors(True)
        self._detail_view.setUniformRowHeights(True)
        self._detail_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._detail_view.setSortingEnabled(True)
        self._detail_view.setModel(self.model)
        self._detail_view.header().setStretchLastSection(False)
        self._detail_view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for _col in range(1, self.model.columnCount()):
            self._detail_view.header().setSectionResizeMode(_col, QHeaderView.ResizeMode.ResizeToContents)
        self._detail_view.header().sortIndicatorChanged.connect(self._on_header_sort)
        self._configure_dnd(self._detail_view)

        # 3. Compact List View
        self._compact_view = _DraggableListView()
        self._compact_view.setObjectName("CompactList")
        self._compact_view.setViewMode(QListView.ViewMode.ListMode)
        self._compact_view.setWrapping(True)
        self._compact_view.setFlow(QListView.Flow.TopToBottom)
        self._compact_view.setResizeMode(QListView.ResizeMode.Adjust)
        self._compact_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._compact_view.setUniformItemSizes(True)
        self._compact_view.setModel(self.model)
        self._configure_dnd(self._compact_view)

        # 4. Gallery View (large preview stage + horizontal filmstrip)
        self._gallery_page = QWidget()
        gal_lay = QVBoxLayout(self._gallery_page)
        gal_lay.setContentsMargins(8, 8, 8, 8)
        gal_lay.setSpacing(8)
        self._gallery_preview = QLabel("Select an item to preview")
        self._gallery_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._gallery_preview.setMinimumHeight(220)
        self._gallery_caption = QLabel("")
        self._gallery_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._gallery_caption.setObjectName("SecondaryLabel")
        self._gallery_strip = _DraggableListView()
        self._gallery_strip.setViewMode(QListView.ViewMode.IconMode)
        self._gallery_strip.setFlow(QListView.Flow.LeftToRight)
        self._gallery_strip.setWrapping(False)
        self._gallery_strip.setFixedHeight(112)
        self._gallery_strip.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._gallery_strip.setModel(self.model)
        self._configure_dnd(self._gallery_strip)
        self._gallery_page.setAcceptDrops(True)
        self._gallery_page.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._gallery_page.customContextMenuRequested.connect(
            lambda pos: self._emit_empty_context(self._gallery_page.mapToGlobal(pos))
        )
        self._gallery_page.installEventFilter(self)
        gal_lay.addWidget(self._gallery_preview, 1)
        gal_lay.addWidget(self._gallery_caption)
        gal_lay.addWidget(self._gallery_strip)

        # 5. Column Browsing View (Miller columns)
        self._column_scroll = QScrollArea()
        self._column_scroll.setWidgetResizable(True)
        self._column_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._column_scroll.setAcceptDrops(True)
        self._column_scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._column_scroll.customContextMenuRequested.connect(
            lambda pos: self._emit_empty_context(self._column_scroll.mapToGlobal(pos))
        )
        self._column_scroll.installEventFilter(self)
        self._column_host = QWidget()
        self._column_layout = QHBoxLayout(self._column_host)
        self._column_layout.setContentsMargins(4, 4, 4, 4)
        self._column_layout.setSpacing(4)
        self._column_scroll.setWidget(self._column_host)

        # 6. Tree Navigation View
        self._tree_nav = _DraggableTreeWidget()
        self._tree_nav.setHeaderLabels(["Name", "Size", "Type", "Modified"])
        self._tree_nav.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._tree_nav.setUniformRowHeights(True)
        self._tree_nav.setDragEnabled(True)
        self._tree_nav.setAcceptDrops(True)
        self._tree_nav.setDropIndicatorShown(True)
        self._tree_nav.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self._tree_nav.viewport().installEventFilter(self)
        self._tree_nav.itemExpanded.connect(self._on_tree_expand)
        self._tree_nav.itemDoubleClicked.connect(self._on_tree_double_click)
        self._tree_nav.itemSelectionChanged.connect(self._on_tree_selection)
        self._tree_nav.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree_nav.customContextMenuRequested.connect(self._on_tree_context)

        # 7. Empty State
        self._empty_state = NiceEmptyState(glyph("folder_open"), "This folder is empty", "Create a folder or drop files here.")
        self._empty_state.setAcceptDrops(True)
        self._empty_state.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._empty_state.customContextMenuRequested.connect(
            lambda pos: self._emit_empty_context(self._empty_state.mapToGlobal(pos))
        )
        self._empty_state.installEventFilter(self)

        self._stack.addWidget(self._grid_view)
        self._stack.addWidget(self._detail_view)
        self._stack.addWidget(self._compact_view)
        self._stack.addWidget(self._gallery_page)
        from nookfm.ui.media_gallery import MediaGalleryView

        self._media_view = MediaGalleryView(self._core)
        self._media_view.selection_changed.connect(self._on_model_selection_changed)
        self._media_view.entry_activated.connect(self.entry_activated.emit)
        self._media_view.context_requested.connect(self.context_menu_requested.emit)
        self._media_view.empty_context_requested.connect(self._emit_empty_context)
        self.model.modelReset.connect(lambda: self._media_view.set_entries(self.model.entries()))
        self.model.modelReset.connect(self._apply_group_spans)
        self._stack.addWidget(self._media_view)
        self._stack.addWidget(self._column_scroll)
        self._stack.addWidget(self._tree_nav)
        self._stack.addWidget(self._empty_state)

        for view in (self._grid_view, self._detail_view, self._compact_view, self._gallery_strip):
            view.setMouseTracking(True)
            view.viewport().setMouseTracking(True)
            view.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            view.entered.connect(lambda idx, v=view: self._on_view_item_entered(v, idx))
            view.selectionModel().selectionChanged.connect(self._on_model_selection_changed)
            view.doubleClicked.connect(self._on_double_click)
            view.clicked.connect(self._on_single_click)
            view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(lambda pos, v=view: self._on_view_context(v, pos))

        self._tree_nav.setMouseTracking(True)
        self._tree_nav.viewport().setMouseTracking(True)
        self._tree_nav.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._tree_nav.itemEntered.connect(self._on_tree_item_entered)
        self._tree_nav.itemClicked.connect(self._on_tree_item_clicked)

        # Long names: keep the extension, and show the full name on hover (files.name_display)
        for _v in (self._detail_view, self._compact_view):
            _v.setItemDelegateForColumn(0, ND.NameColumnDelegate(self._core.config, _v))
        tok = self._core.themes.current_tokens
        self._name_hover = {
            self._grid_view: ND.NameHoverController(self._grid_view, self._core.config, tok, True),
            self._detail_view: ND.NameHoverController(self._detail_view, self._core.config, tok, False),
            self._compact_view: ND.NameHoverController(self._compact_view, self._core.config, tok, False),
        }
        self.apply_settings()
        self.set_view_mode(self._view_mode)

    def _configure_dnd(self, view: QAbstractItemView) -> None:
        view.setDragEnabled(True)
        view.setAcceptDrops(True)
        view.setDropIndicatorShown(True)
        view.setDragDropOverwriteMode(False)
        view.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        view.setDefaultDropAction(Qt.DropAction.MoveAction)
        view.viewport().setAcceptDrops(True)
        view.viewport().installEventFilter(self)

    def _set_drop_hover_path(self, path: Optional[Path]) -> None:
        if self._drop_hover_path != path:
            self._drop_hover_path = path
        if getattr(self._grid_delegate, "_drop_hover_path", None) != path:
            self._grid_delegate.set_drop_hover_path(path)
            self._grid_view.viewport().update()
        active_view = self._active_item_view()
        if active_view is not None and active_view is not self._grid_view:
            active_view.viewport().update()

    def _on_spring_hover_folder(self, _key: object, target_dir: object) -> None:
        if not is_qt_valid(self) or self._special_mode in ("trash", "recent"):
            return
        if not isinstance(target_dir, Path) or not target_dir.is_dir():
            return
        if target_dir == self._current_dir:
            return
        self._set_drop_hover_path(None)
        self._reset_hover_state()
        self.navigate_requested.emit(target_dir)

    def special_mode(self) -> str:
        return self._special_mode

    @property
    def directory(self) -> Path:
        return self._current_dir

    def show_loading(self, directory: Path) -> None:
        """Show a loading state while a folder is read off the UI thread."""
        self._reset_hover_state()
        self._special_mode = ""
        self._trash_banner.hide()
        self._maybe_reset_filter(directory)
        self._current_dir = directory
        self.model.set_entries([])
        self._empty_state.icon_label.setText("⏳")
        self._empty_state.title_label.setText("Loading…")
        self._empty_state.subtitle_label.setText(str(directory))
        self._stack.setCurrentWidget(self._empty_state)

    def active_context_dir(self) -> Path:
        return self._context_dir_override or self._current_dir

    def scroll_position(self) -> int:
        view = self._active_item_view()
        if view is not None:
            return int(view.verticalScrollBar().value())
        w = self._stack.currentWidget()
        if w is self._tree_nav:
            return int(self._tree_nav.verticalScrollBar().value())
        if w is self._column_scroll:
            return int(self._column_scroll.horizontalScrollBar().value())
        return 0

    def restore_scroll_position(self, value: int) -> None:
        pos = max(0, int(value))
        view = self._active_item_view()
        if view is not None:
            view.verticalScrollBar().setValue(pos)
            return
        w = self._stack.currentWidget()
        if w is self._tree_nav:
            self._tree_nav.verticalScrollBar().setValue(pos)
        elif w is self._column_scroll:
            self._column_scroll.horizontalScrollBar().setValue(pos)

    def _resolve_drop_target_info(self, watched: QObject, pos: QPoint) -> tuple[Optional[Path], Optional[Path]]:
        """Return (target_dir, hovered_folder_entry_path_or_none)."""
        if self._special_mode in ("trash", "recent"):
            return None, None
        if isinstance(watched, QWidget):
            parent_view = watched.parent()
            if parent_view in (self._grid_view, self._detail_view, self._compact_view, self._gallery_strip):
                idx = parent_view.indexAt(pos)
                if idx.isValid():
                    entry: Optional[FileEntry] = self.model.entry_at(idx.row())
                    if entry is not None and entry.is_dir:
                        return entry.path, entry.path
                return (None if self._special_mode else self._current_dir), None
            if parent_view is self._tree_nav:
                item = self._tree_nav.itemAt(pos)
                if item is not None:
                    entry = item.data(0, ROLE_ENTRY)
                    if isinstance(entry, FileEntry) and entry.is_dir:
                        return entry.path, entry.path
                return (None if self._special_mode else self._current_dir), None
            if isinstance(parent_view, _ColumnListWidget):
                item = parent_view.itemAt(pos)
                if item is not None:
                    entry = item.data(ROLE_ENTRY)
                    if isinstance(entry, FileEntry) and entry.is_dir:
                        return entry.path, entry.path
                return parent_view.directory, None
        if watched in (self._gallery_page, self._column_scroll, self._empty_state):
            return (None if self._special_mode else self._current_dir), None
        return None, None

    def _resolve_drop_target(self, watched: QObject, pos: QPoint) -> Optional[Path]:
        target_dir, _ = self._resolve_drop_target_info(watched, pos)
        return target_dir

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.MouseButtonPress:
            self._last_press_button = event.button()  # type: ignore[attr-defined]
            self.pane_interacted.emit()
            return False

        if etype == QEvent.Type.DragEnter:
            self.pane_interacted.emit()
            drop_ev = event  # type: ignore[assignment]
            if drop_ev.mimeData().hasUrls() and self._special_mode not in ("trash", "recent"):
                # Always accept DragEnter for local URLs so DragMove continues firing across child folders
                drop_ev.acceptProposedAction()
                return True
            drop_ev.ignore()
            return True

        if etype == QEvent.Type.DragMove:
            drop_ev = event  # type: ignore[assignment]
            sources = extract_local_paths_from_mime(drop_ev.mimeData())
            pos = drop_ev.position().toPoint() if hasattr(drop_ev, "position") else QPoint(0, 0)
            target_dir, hover_folder = self._resolve_drop_target_info(watched, pos)

            # Spring-loaded Thunar-style auto-open when hovering dragged item over a folder
            spring_enabled = bool(self._core.config.get("files.spring_loaded_enabled", True))
            if (
                spring_enabled
                and sources
                and hover_folder is not None
                and hover_folder != self._current_dir
                and can_spring_hover_directory(sources, hover_folder)
            ):
                self._spring_hover.arm(str(hover_folder), hover_folder)
            else:
                self._spring_hover.cancel()

            if sources and target_dir is not None:
                mods = drop_ev.modifiers()
                op = resolve_drop_operation(
                    bool(mods & Qt.KeyboardModifier.ControlModifier),
                    bool(mods & Qt.KeyboardModifier.ShiftModifier),
                    bool(mods & Qt.KeyboardModifier.AltModifier),
                    sources,
                    target_dir,
                )
                if can_drop_onto_directory(sources, target_dir, operation=op):
                    self._set_drop_hover_path(hover_folder)
                    action = (
                        Qt.DropAction.LinkAction
                        if op == "symlink"
                        else (Qt.DropAction.CopyAction if op == "copy" else Qt.DropAction.MoveAction)
                    )
                    drop_ev.setDropAction(action)
                    drop_ev.accept()
                    return True
            self._set_drop_hover_path(None)
            drop_ev.ignore()
            return True

        if etype == QEvent.Type.DragLeave:
            self._spring_hover.cancel()
            self._set_drop_hover_path(None)
            return False

        if etype == QEvent.Type.Drop:
            self.pane_interacted.emit()
            self._spring_hover.cancel()
            self._set_drop_hover_path(None)
            drop_ev = event  # type: ignore[assignment]
            sources = extract_local_paths_from_mime(drop_ev.mimeData())
            pos = drop_ev.position().toPoint() if hasattr(drop_ev, "position") else QPoint(0, 0)
            target_dir = self._resolve_drop_target(watched, pos)
            if sources and target_dir is not None:
                mods = drop_ev.modifiers()
                op = resolve_drop_operation(
                    bool(mods & Qt.KeyboardModifier.ControlModifier),
                    bool(mods & Qt.KeyboardModifier.ShiftModifier),
                    bool(mods & Qt.KeyboardModifier.AltModifier),
                    sources,
                    target_dir,
                )
                if can_drop_onto_directory(sources, target_dir, operation=op):
                    drop_ev.acceptProposedAction()
                    self.files_dropped.emit(sources, target_dir, op)
                    return True
            drop_ev.ignore()
            return True
        if etype == QEvent.Type.Leave:
            self._hover_timer.stop()
            self._hover_target = (self._hover_epoch, None, None)
            return False

        if etype in (QEvent.Type.MouseMove, QEvent.Type.HoverMove) and isinstance(watched, QWidget):
            parent_view = watched.parent()
            pos = event.position().toPoint() if hasattr(event, "position") else QPoint(0, 0)
            if parent_view in (self._grid_view, self._detail_view, self._compact_view, self._gallery_strip):
                idx = parent_view.indexAt(pos)
                if idx.isValid():
                    self._on_view_item_entered(parent_view, idx)
                else:
                    self._hover_timer.stop()
                    self._hover_target = (self._hover_epoch, None, None)
            elif parent_view is self._tree_nav:
                item = self._tree_nav.itemAt(pos)
                if item is not None:
                    self._on_tree_item_entered(item, 0)
                else:
                    self._hover_timer.stop()
                    self._hover_target = (self._hover_epoch, None, None)
            elif isinstance(parent_view, _ColumnListWidget):
                item = parent_view.itemAt(pos)
                if item is not None:
                    self._on_column_item_entered(parent_view, item)
                else:
                    self._hover_timer.stop()
                    self._hover_target = (self._hover_epoch, None, None)
            return False

        return super().eventFilter(watched, event)

    def _reset_hover_state(self) -> None:
        self._hover_epoch += 1
        try:
            self._hover_timer.stop()
        except Exception:
            pass
        self._hover_target = (self._hover_epoch, None, None)

    def cleanup(self) -> None:
        mark_destroyed(self)
        self._reset_hover_state()
        if is_qt_valid(self._spring_hover):
            self._spring_hover.cleanup()

    def _click_mode(self) -> str:
        """'single' when 'Select on hover, open on single click' is on, else the click setting."""
        if bool(self._core.config.get("files.hover_open", False)):
            return "single"
        return str(self._core.config.get("general.click_mode", "double"))

    def _is_hover_select_enabled(self) -> bool:
        if bool(self._core.config.get("files.hover_open", False)):
            return True
        click_mode = self._click_mode()
        hover_mode = str(self._core.config.get("files.hover_select_mode", "single_click_only"))
        legacy_flag = bool(self._core.config.get("files.single_click_select", True))
        return should_hover_select(click_mode, hover_mode, legacy_flag)

    def _on_view_item_entered(self, view: QAbstractItemView, index: QModelIndex) -> None:
        ctl = getattr(self, "_name_hover", {}).get(view)
        if ctl is not None:
            ctl.hovered(index)
        if not self._is_hover_select_enabled() or not index.isValid():
            return
        row = index.row()
        col0 = self.model.index(row, 0)
        if not col0.isValid():
            return
        # Avoid restarting the timer while moving within the same row (e.g. across Detailed columns)
        cur_epoch, cur_view, cur_target = self._hover_target
        if (
            cur_epoch == self._hover_epoch
            and cur_view is view
            and isinstance(cur_target, QPersistentModelIndex)
            and cur_target.isValid()
            and cur_target.row() == row
            and self._hover_timer.isActive()
        ):
            return
        sel = view.selectionModel()
        if sel is not None:
            selected_rows = {idx.row() for idx in sel.selectedIndexes()}
            if selected_rows == {row}:
                return
        delay = max(0, int(self._core.config.get("files.hover_select_delay_ms", 180)))
        self._hover_target = (self._hover_epoch, view, QPersistentModelIndex(col0))
        if delay <= 0:
            self._commit_hover_selection()
        else:
            self._hover_timer.start(delay)

    def _on_tree_item_entered(self, item: QTreeWidgetItem, _col: int) -> None:
        if not self._is_hover_select_enabled() or item is None:
            return
        entry = item.data(0, ROLE_ENTRY)
        if not isinstance(entry, FileEntry):
            return
        cur_epoch, cur_view, cur_target = self._hover_target
        if (
            cur_epoch == self._hover_epoch
            and cur_view is self._tree_nav
            and cur_target == entry.path
            and self._hover_timer.isActive()
        ):
            return
        if self._tree_nav.selectedItems() == [item]:
            return
        delay = max(0, int(self._core.config.get("files.hover_select_delay_ms", 180)))
        self._hover_target = (self._hover_epoch, self._tree_nav, entry.path)
        if delay <= 0:
            self._commit_hover_selection()
        else:
            self._hover_timer.start(delay)

    def _on_column_item_entered(self, lst: _ColumnListWidget, item: QListWidgetItem) -> None:
        if not self._is_hover_select_enabled() or item is None:
            return
        entry = item.data(ROLE_ENTRY)
        if not isinstance(entry, FileEntry):
            return
        cur_epoch, cur_view, cur_target = self._hover_target
        if (
            cur_epoch == self._hover_epoch
            and cur_view is lst
            and cur_target == entry.path
            and self._hover_timer.isActive()
        ):
            return
        if lst.selectedItems() == [item]:
            return
        delay = max(0, int(self._core.config.get("files.hover_select_delay_ms", 180)))
        self._hover_target = (self._hover_epoch, lst, entry.path)
        if delay <= 0:
            self._commit_hover_selection()
        else:
            self._hover_timer.start(delay)

    def _find_tree_item_by_path(self, target_path: Path) -> Optional[QTreeWidgetItem]:
        stack = [self._tree_nav.topLevelItem(i) for i in range(self._tree_nav.topLevelItemCount())]
        while stack:
            it = stack.pop()
            if it is None:
                continue
            e = it.data(0, ROLE_ENTRY)
            if isinstance(e, FileEntry) and e.path == target_path:
                return it
            for c_idx in range(it.childCount()):
                stack.append(it.child(c_idx))
        return None

    @staticmethod
    def _view_has_multi_selection(view: Any) -> bool:
        try:
            if isinstance(view, (QTreeWidget, QListWidget)):
                return len(view.selectedItems()) > 1
            sel = view.selectionModel()
            if sel is not None:
                return len({i.row() for i in sel.selectedIndexes()}) > 1
        except Exception:
            pass
        return False

    def _commit_hover_selection(self) -> None:
        if not is_qt_valid(self) or not self._is_hover_select_enabled():
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton or QApplication.activePopupWidget() is not None:
            return
        mods = QApplication.keyboardModifiers()
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            return
        epoch, view, target = self._hover_target
        if epoch != self._hover_epoch or view is None or target is None or not is_qt_valid(view) or not view.isVisible():
            return
        if self._view_has_multi_selection(view):
            return  # a chosen group stays put; hovering must not collapse it before a right-click
        if view is self._tree_nav and isinstance(target, Path):
            item = self._find_tree_item_by_path(target)
            if item is not None:
                self._tree_nav.clearSelection()
                item.setSelected(True)
                self._tree_nav.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
                self._tree_nav.viewport().update()
        elif isinstance(view, _ColumnListWidget) and isinstance(target, Path):
            for i in range(view.count()):
                it = view.item(i)
                e = it.data(ROLE_ENTRY) if it is not None else None
                if isinstance(e, FileEntry) and e.path == target:
                    view.clearSelection()
                    it.setSelected(True)
                    view.setCurrentItem(it, QItemSelectionModel.SelectionFlag.NoUpdate)
                    self._column_selected = [e]
                    self.selection_changed.emit([e])
                    view.viewport().update()
                    break
        elif isinstance(view, QAbstractItemView) and isinstance(target, QPersistentModelIndex) and target.isValid():
            if target.model() is not self.model:
                return
            idx = self.model.index(target.row(), 0)
            if not idx.isValid():
                return
            sel = view.selectionModel()
            if sel is not None:
                flags = QItemSelectionModel.SelectionFlag.ClearAndSelect
                if view is self._detail_view:
                    flags |= QItemSelectionModel.SelectionFlag.Rows
                sel.select(idx, flags)
                sel.setCurrentIndex(idx, QItemSelectionModel.SelectionFlag.NoUpdate)
                view.viewport().update()

    def apply_look(self, config) -> None:
        """Take the file area's look from the look registry and match the theme's palette."""
        from nookfm.design.parts import atlas_qss_for, part_style, set_style_if_changed
        from nookfm.design.presets import files_overlay_qss

        if part_style(config, "files") == "atlas":
            self.setObjectName("FileArea")
            self.setAttribute(Qt.WA_StyledBackground, True)
            set_style_if_changed(self, atlas_qss_for(config, "files") + files_overlay_qss(config))
            self._detail_view.setAlternatingRowColors(False)
            self._detail_view.header().setHighlightSections(False)
            for view in (self._grid_view, self._detail_view, self._compact_view, self._gallery_strip, self._tree_nav):
                view.setFrameShape(QFrame.Shape.NoFrame)
        else:
            self.setObjectName("")
            set_style_if_changed(self, files_overlay_qss(config))
            self._detail_view.setAlternatingRowColors(True)
            self._detail_view.header().setHighlightSections(True)
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    def apply_settings(self) -> None:
        tokens = self._core.themes.current_tokens()
        self._grid_delegate.refresh_tokens()
        show_ext = bool(self._core.config.get("appearance.show_extensions", True))
        self.model.set_theme_hints(tokens.colors.accent, tokens.colors.is_dark, show_ext)

        icon_sz = int(self._core.config.get("appearance.icon_size", tokens.spacing.icon_lg))
        spacing = int(self._core.config.get("appearance.grid_spacing", tokens.spacing.grid_spacing))
        label_mode = str(self._core.config.get("appearance.file_labels", "two_lines"))
        self._grid_delegate.set_metrics(icon_sz, label_mode, ND.name_mode(self._core.config))
        self.model.set_card_size(icon_sz)
        self._grid_view.setIconSize(QSize(icon_sz, icon_sz))
        self._grid_view.setSpacing(spacing)
        self._gallery_strip.setIconSize(QSize(64, 64))
        self._media_view.apply_settings()
        list_icon_px = int(self._core.config.get("files.list_icon_size", 32) or 20)
        list_icon_px = max(16, min(48, list_icon_px))
        self._list_icon_px = list_icon_px
        self._compact_view.setIconSize(QSize(list_icon_px, list_icon_px))
        self._detail_view.setIconSize(QSize(list_icon_px, list_icon_px))

        single_open = self._click_mode() == "single"
        cursor = Qt.CursorShape.PointingHandCursor if single_open else Qt.CursorShape.ArrowCursor
        for v in (self._grid_view, self._detail_view, self._compact_view, self._gallery_strip, self._tree_nav):
            v.viewport().setCursor(cursor)
        for col_lst in self._column_host.findChildren(_ColumnListWidget):
            col_lst.viewport().setCursor(cursor)

        # Visible columns in detailed view
        vis_cols = set(self._core.config.get("files.visible_columns", ["name", "size", "type", "modified", "git", "tags"]) or [])
        col_map = {1: "size", 2: "type", 3: "modified", 4: "permissions", 5: "git", 6: "tags"}
        for idx, key in col_map.items():
            self._detail_view.setColumnHidden(idx, key not in vis_cols)

    def set_view_mode(self, mode: str) -> None:
        self._reset_hover_state()
        self._view_mode = mode
        if not self.model.entries() and mode not in ("column", "tree"):
            self._stack.setCurrentWidget(self._empty_state)
            return
        mapping = {
            "grid": self._grid_view,
            "detailed": self._detail_view,
            "compact": self._compact_view,
            "gallery": self._gallery_page,
            "media": self._media_view,
            "column": self._column_scroll,
            "tree": self._tree_nav,
        }
        target = mapping.get(mode, self._grid_view)
        self._stack.setCurrentWidget(target)
        self.model.set_group_by(str(self._core.config.get("files.group_by", "none")) if mode == "detailed" else "")
        self._apply_group_spans()
        if mode == "column" and not self._special_mode:
            self._rebuild_columns(self._current_dir)
        elif mode == "tree" and not self._special_mode:
            self._rebuild_tree(self._current_dir)
        elif mode == "gallery":
            self._update_gallery_stage()

    def set_directory_entries(self, directory: Path, entries: list[FileEntry]) -> None:
        self._reset_hover_state()
        self._special_mode = ""
        self._trash_banner.hide()
        self._maybe_reset_filter(directory)
        self._current_dir = directory
        self._all_entries = list(entries)
        self.model.set_entries(self._filtered_entries())
        if not entries and self._view_mode not in ("column", "tree"):
            self._empty_state.icon_label.setText(glyph("folder_open"))
            self._empty_state.title_label.setText("This folder is empty")
            self._empty_state.subtitle_label.setText("Right-click to create a folder or file.")
            self._stack.setCurrentWidget(self._empty_state)
        else:
            self.set_view_mode(self._view_mode)

    def set_special_entries(self, mode: str, entries: list[FileEntry], trash_items: list[TrashedItem] | None = None) -> None:
        self._reset_hover_state()
        self._special_mode = mode
        self._trash_items = trash_items or []
        if mode == "trash":
            self._trash_banner.show()
            self._trash_info.setText(f"Trash · {len(self._trash_items)} items")
        else:
            self._trash_banner.hide()
        self._all_entries = list(entries)
        self.model.set_entries(self._filtered_entries())
        if not entries:
            msg = {"trash": "Trash is empty", "tag": "Nothing tagged yet"}.get(mode, "No items found")
            self._empty_state.title_label.setText(msg)
            self._empty_state.subtitle_label.setText(
                "Right-click a file and use Tags to add one" if mode == "tag" else ""
            )
            self._stack.setCurrentWidget(self._empty_state)
        else:
            target = self._detail_view if mode == "search" else {
                "grid": self._grid_view,
                "detailed": self._detail_view,
                "compact": self._compact_view,
                "gallery": self._gallery_page,
                "media": self._media_view,
            }.get(self._view_mode, self._detail_view)
            self._stack.setCurrentWidget(target)

    def _active_item_view(self) -> Optional[QAbstractItemView]:
        w = self._stack.currentWidget()
        if w in (self._grid_view, self._detail_view, self._compact_view):
            return w
        if w is self._gallery_page:
            return self._gallery_strip
        return None

    def supports_inline_rename(self) -> bool:
        """True when the current view can edit a row in place."""
        return self._stack.currentWidget() in (self._grid_view, self._detail_view, self._compact_view)

    def index_for_path(self, path: Path) -> Optional[QModelIndex]:
        target = str(path)
        for row, entry in enumerate(self.model.entries()):
            if str(entry.path) == target:
                return self.model.index(row, 0)
        return None

    def focus_view(self) -> None:
        """Give the file list keyboard focus so typing and arrows work on launch."""
        view = self._active_item_view()
        if view is not None:
            view.setFocus()

    def set_group_by(self, key: str) -> None:
        """Group the detailed list; the choice is remembered in settings."""
        value = key if key in ("type", "date", "size", "name") else "none"
        self._core.config.set("files.group_by", value)
        if self._view_mode == "detailed":
            self.model.set_group_by(value)
            self._apply_group_spans()

    def _apply_group_spans(self) -> None:
        """A group header spans the whole row so its label is not cut at the Name column."""
        view = self._detail_view
        previous = getattr(self, "_spanned_rows", [])
        grouped = bool(self.model.group_by())
        if not grouped and not previous:
            return  # flat list: nothing to span, and 20k Python calls per listing is pure cost
        root = QModelIndex()
        for row in previous:
            view.setFirstColumnSpanned(row, root, False)
        rows = [r for r in range(self.model.rowCount()) if self.model.is_group_header(r)] if grouped else []
        for row in rows:
            view.setFirstColumnSpanned(row, root, True)
        self._spanned_rows = rows

    def refresh_tags(self) -> None:
        """Repaint the Tags column after a star or tag change."""
        rows = self.model.rowCount()
        if rows:
            self.model.dataChanged.emit(
                self.model.index(0, self.model.TAGS_COLUMN),
                self.model.index(rows - 1, self.model.TAGS_COLUMN),
            )

    def selected_entries(self) -> list[FileEntry]:
        w = self._stack.currentWidget()
        if w is self._tree_nav:
            out: list[FileEntry] = []
            for item in self._tree_nav.selectedItems():
                e = item.data(0, ROLE_ENTRY)
                if isinstance(e, FileEntry):
                    out.append(e)
            return out
        if w is self._column_scroll:
            return list(getattr(self, "_column_selected", []))
        if w is self._media_view:
            return self._media_view.selected_entries()
        view = self._active_item_view()
        if view is None or view.selectionModel() is None:
            return []
        rows = sorted({idx.row() for idx in view.selectionModel().selectedIndexes()})
        entries = [self.model.entry_at(r) for r in rows]
        return [e for e in entries if e is not None]

    def select_all(self) -> None:
        if self._stack.currentWidget() is self._media_view:
            self._media_view.select_all()
            return
        view = self._active_item_view()
        if view is not None:
            view.selectAll()

    @staticmethod
    def names_matching(names: list[str], pattern: str) -> list[int]:
        """Indexes of names matching any space-separated glob, ignoring case."""
        import fnmatch

        globs = [g.lower() for g in pattern.split() if g]
        if not globs:
            return []
        return [i for i, n in enumerate(names) if any(fnmatch.fnmatchcase(n.lower(), g) for g in globs)]

    def select_by_pattern(self, pattern: str) -> int:
        """Add every matching row to the selection; returns how many matched."""
        view = self._active_item_view()
        if view is None or view.selectionModel() is None:
            return 0
        entries = self.model.entries()
        rows = self.names_matching([e.name for e in entries], pattern)
        if not rows:
            return 0
        from PySide6.QtCore import QItemSelection, QItemSelectionModel

        sel = QItemSelection()
        last = self.model.columnCount() - 1
        for r in rows:
            sel.select(self.model.index(r, 0), self.model.index(r, last))
        view.selectionModel().select(sel, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
        return len(rows)

    def invert_selection(self) -> None:
        view = self._active_item_view()
        if view is None:
            return
        sel = view.selectionModel()
        if sel is None:
            return
        from PySide6.QtCore import QItemSelection, QItemSelectionModel

        new_sel = QItemSelection()
        for r in range(self.model.rowCount()):
            idx = self.model.index(r, 0)
            if not sel.isRowSelected(r, QModelIndex()):
                new_sel.select(idx, self.model.index(r, self.model.columnCount() - 1))
        sel.select(new_sel, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def _maybe_reset_filter(self, directory: Path) -> None:
        if directory == self._current_dir or not self._filter_text:
            return
        if bool(self._core.config.get("files.quick_filter_keep_on_navigate", False)):
            return
        self._filter_text = ""
        self._filter_edit.blockSignals(True)
        self._filter_edit.clear()
        self._filter_edit.blockSignals(False)
        self._filter_count.setText("")
        self._filter_row.hide()

    def _filtered_entries(self) -> list[FileEntry]:
        text = self._filter_text.strip().lower()
        if not text:
            return list(self._all_entries)
        return [e for e in self._all_entries if text in e.name.lower()]

    def _on_filter_text_changed(self, text: str) -> None:
        self._filter_text = text
        entries = self._filtered_entries()
        self.model.set_entries(entries)
        self._filter_count.setText(f"{len(entries)} of {len(self._all_entries)}" if text.strip() else "")
        if text.strip() and not entries and not self._special_mode:
            self._empty_state.icon_label.setText(glyph("folder_open"))
            self._empty_state.title_label.setText("Nothing matches that filter")
            self._empty_state.subtitle_label.setText("Press Esc to clear it.")
            self._stack.setCurrentWidget(self._empty_state)
        elif entries:
            self.set_view_mode(self._view_mode)

    def toggle_filter_bar(self, show: bool | None = None) -> None:
        """Show or hide the quick filter row and put the cursor in it."""
        if not bool(self._core.config.get("files.quick_filter_enabled", True)):
            return
        visible = (not self._filter_row.isVisible()) if show is None else bool(show)
        self._filter_row.setVisible(visible)
        if visible:
            self._filter_edit.setFocus()
            self._filter_edit.selectAll()

    def clear_filter(self) -> None:
        self._filter_edit.clear()
        self._filter_row.hide()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        from PySide6.QtCore import Qt as _Qt

        if event.key() == _Qt.Key.Key_Escape and self._filter_row.isVisible():
            self.clear_filter()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_app_icon_ready(self, _path: str) -> None:
        """Repaint icons once an extracted program icon lands on disk."""
        try:
            rows = self.model.rowCount()
            if rows:
                self.model.dataChanged.emit(
                    self.model.index(0, 0), self.model.index(rows - 1, self.model.columnCount() - 1)
                )
        except Exception:
            pass

    def _on_repo_card_ready(self, path_str: str) -> None:
        """Repaint a folder tile once its repository card has its branch."""
        try:
            row = self.model.row_for_path(path_str)
            if row >= 0:
                idx = self.model.index(row, 0)
                self.model.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])
        except Exception:
            pass

    def _on_model_selection_changed(self) -> None:
        entries = self.selected_entries()
        self.selection_changed.emit(entries)
        if self._stack.currentWidget() is self._gallery_page:
            self._update_gallery_stage()

    def _update_gallery_stage(self) -> None:
        sel = self.selected_entries()
        entry = sel[0] if sel else (self.model.entry_at(0))
        if entry is None:
            self._gallery_preview.setText("No items in folder")
            self._gallery_caption.setText("")
            return
        self._gallery_caption.setText(f"{entry.name} · {entry.mime_type} · {format_size(entry.size) if not entry.is_dir else 'Folder'}")
        if entry.category == "image" and entry.size <= 20 * 1024 * 1024:
            pix = QPixmap(str(entry.path))
            if not pix.isNull():
                scaled = pix.scaled(640, 380, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self._gallery_preview.setPixmap(scaled)
                return
        thumb = self._core.thumbnails.get_cached(entry.path, 320)
        if thumb:
            pix = QPixmap(str(thumb))
            if not pix.isNull():
                self._gallery_preview.setPixmap(pix)
                return
        self._gallery_preview.setPixmap(category_icon(entry.category, size=96).pixmap(96, 96))

    def _left_click(self) -> bool:
        """Qt also reports a right-button release as a click; only the left button may open or select."""
        return getattr(self, "_last_press_button", Qt.MouseButton.LeftButton) == Qt.MouseButton.LeftButton

    def _on_single_click(self, index: QModelIndex) -> None:
        if self._left_click() and self._click_mode() == "single":
            mods = QApplication.keyboardModifiers()
            if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
                return
            entry = self.model.entry_at(index.row())
            if entry is not None:
                self.entry_activated.emit(entry)

    def _on_double_click(self, index: QModelIndex) -> None:
        if self._click_mode() == "single":
            return
        entry = self.model.entry_at(index.row())
        if entry is not None:
            self.entry_activated.emit(entry)

    def _on_header_sort(self, section: int, order: Qt.SortOrder) -> None:
        mapping = {0: "name", 1: "size", 2: "type", 3: "modified"}
        key = mapping.get(section, "name")
        self.sort_requested.emit(key, order == Qt.SortOrder.AscendingOrder)

    def _emit_empty_context(self, global_pos: QPoint) -> None:
        self.pane_interacted.emit()
        self._context_dir_override = None
        self.context_menu_requested.emit(global_pos, [])

    def _on_view_context(self, view: QAbstractItemView, pos: QPoint) -> None:
        self.pane_interacted.emit()
        self._context_dir_override = None
        idx = view.indexAt(pos)
        sel = view.selectionModel()
        if idx.isValid() and sel is not None:
            if not sel.isRowSelected(idx.row(), QModelIndex()):
                sel.clearSelection()
                sel.select(idx, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
            entries = self.selected_entries()
        else:
            if sel is not None:
                sel.clearSelection()
            entries = []
        self.context_menu_requested.emit(view.viewport().mapToGlobal(pos), entries)

    # --- Column Browsing Mode (Miller columns) ---
    def _rebuild_columns(self, target: Path) -> None:
        self._reset_hover_state()
        clear_focus_safely(self._column_host)
        while self._column_layout.count():
            it = self._column_layout.takeAt(0)
            if it.widget():
                w = it.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._column_selected: list[FileEntry] = []

        # Show up to last 4 ancestor columns cleanly so 1366px stays crisp
        chain: list[Path] = []
        cur = target
        for _ in range(4):
            chain.append(cur)
            if cur.parent == cur:
                break
            cur = cur.parent
        chain.reverse()

        show_hidden = bool(self._core.config.get("files.show_hidden", False))
        for idx, col_dir in enumerate(chain):
            lst = _ColumnListWidget(col_dir)
            lst.setMinimumWidth(210)
            lst.setMaximumWidth(270)
            lst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            lst.setDragEnabled(True)
            lst.setAcceptDrops(True)
            lst.setDropIndicatorShown(True)
            lst.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
            lst.setMouseTracking(True)
            lst.viewport().setMouseTracking(True)
            lst.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            single_open = self._click_mode() == "single"
            lst.viewport().setCursor(Qt.CursorShape.PointingHandCursor if single_open else Qt.CursorShape.ArrowCursor)
            lst.viewport().installEventFilter(self)
            try:
                entries = self._core.browser.list_directory(col_dir, show_hidden=show_hidden)
            except OSError:
                entries = []
            next_child = chain[idx + 1] if idx + 1 < len(chain) else None
            for e in entries:
                item = QListWidgetItem(category_icon(e.category, size=getattr(self, "_list_icon_px", 32)), e.name)
                item.setData(ROLE_ENTRY, e)
                lst.addItem(item)
                if next_child and e.path == next_child:
                    lst.setCurrentItem(item)
            lst.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            lst.customContextMenuRequested.connect(lambda pos, w=lst: self._on_column_context(w, pos))
            lst.itemEntered.connect(lambda it, w=lst: self._on_column_item_entered(w, it))
            lst.itemClicked.connect(self._on_column_item_clicked)
            lst.itemDoubleClicked.connect(self._on_column_item_double)
            self._column_layout.addWidget(lst)
        self._column_layout.addStretch(1)

    def _on_column_context(self, lst: _ColumnListWidget, pos: QPoint) -> None:
        self.pane_interacted.emit()
        self._context_dir_override = lst.directory
        item = lst.itemAt(pos)
        if item is not None:
            entry: Optional[FileEntry] = item.data(ROLE_ENTRY)
            if not item.isSelected():
                lst.clearSelection()
                item.setSelected(True)
                lst.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
            entries = [
                it.data(ROLE_ENTRY)
                for it in lst.selectedItems()
                if isinstance(it.data(ROLE_ENTRY), FileEntry)
            ]
            if not entries and isinstance(entry, FileEntry):
                entries = [entry]
            self._column_selected = entries
        else:
            lst.clearSelection()
            self._column_selected = []
            entries = []
        self.selection_changed.emit(entries)
        try:
            self.context_menu_requested.emit(lst.viewport().mapToGlobal(pos), entries)
        finally:
            self._context_dir_override = None

    def _on_column_item_clicked(self, item: QListWidgetItem) -> None:
        self.pane_interacted.emit()
        if not self._left_click():
            return
        entry: Optional[FileEntry] = item.data(ROLE_ENTRY)
        if entry is None:
            return
        self._column_selected = [entry]
        self.selection_changed.emit([entry])
        if entry.is_dir:
            self.navigate_requested.emit(entry.path)

    def _on_column_item_double(self, item: QListWidgetItem) -> None:
        self.pane_interacted.emit()
        entry: Optional[FileEntry] = item.data(ROLE_ENTRY)
        if entry is not None:
            self.entry_activated.emit(entry)

    # --- Optional Tree View Mode ---
    def _rebuild_tree(self, root_dir: Path) -> None:
        self._reset_hover_state()
        self._tree_nav.clear()
        show_hidden = bool(self._core.config.get("files.show_hidden", False))
        try:
            entries = self._core.browser.list_directory(root_dir, show_hidden=show_hidden)
        except OSError:
            entries = []
        for e in entries:
            self._tree_nav.addTopLevelItem(self._make_tree_item(e))

    def _make_tree_item(self, e: FileEntry) -> QTreeWidgetItem:
        it = QTreeWidgetItem([
            e.name,
            "Folder" if e.is_dir else format_size(e.size),
            e.mime_type,
            format_timestamp(e.modified),
        ])
        it.setIcon(0, category_icon(e.category, size=getattr(self, "_list_icon_px", 32)))
        it.setData(0, ROLE_ENTRY, e)
        if e.is_dir:
            placeholder = QTreeWidgetItem(["Loading..."])
            it.addChild(placeholder)
        return it

    def _on_tree_expand(self, item: QTreeWidgetItem) -> None:
        entry: Optional[FileEntry] = item.data(0, ROLE_ENTRY)
        if not entry or not entry.is_dir:
            return
        if item.childCount() == 1 and item.child(0).text(0) == "Loading...":
            item.takeChildren()
            show_hidden = bool(self._core.config.get("files.show_hidden", False))
            try:
                children = self._core.browser.list_directory(entry.path, show_hidden=show_hidden)
            except OSError:
                children = []
            for ch in children:
                item.addChild(self._make_tree_item(ch))

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if self._left_click() and self._click_mode() == "single":
            mods = QApplication.keyboardModifiers()
            if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
                return
            entry: Optional[FileEntry] = item.data(0, ROLE_ENTRY)
            if entry is not None:
                self.entry_activated.emit(entry)

    def _on_tree_double_click(self, item: QTreeWidgetItem) -> None:
        if self._click_mode() == "single":
            return
        entry: Optional[FileEntry] = item.data(0, ROLE_ENTRY)
        if entry is not None:
            self.entry_activated.emit(entry)

    def _on_tree_selection(self) -> None:
        self.selection_changed.emit(self.selected_entries())

    def _on_tree_context(self, pos: QPoint) -> None:
        self.pane_interacted.emit()
        self._context_dir_override = None
        item = self._tree_nav.itemAt(pos)
        if item is not None:
            if not item.isSelected():
                self._tree_nav.clearSelection()
                item.setSelected(True)
                self._tree_nav.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            entries = self.selected_entries()
        else:
            self._tree_nav.clearSelection()
            entries = []
        self.context_menu_requested.emit(self._tree_nav.viewport().mapToGlobal(pos), entries)

    def _emit_trash_restore(self) -> None:
        selected_paths = {e.path for e in self.selected_entries()}
        targets = [t for t in self._trash_items if t.trash_file in selected_paths]
        if targets:
            self.trash_restore_requested.emit(targets)

    def _emit_trash_delete(self) -> None:
        selected_paths = {e.path for e in self.selected_entries()}
        targets = [t for t in self._trash_items if t.trash_file in selected_paths]
        if targets:
            self.trash_delete_requested.emit(targets)


class _DraggableListView(QListView):
    """QListView subclass guaranteeing reliable QDrag URI initiation across IconMode & ListMode."""

    def startDrag(self, supportedActions) -> None:  # noqa: N802
        indexes = self.selectedIndexes()
        if not indexes:
            return
        seen: set[str] = set()
        paths: list[Path] = []
        first_entry: Optional[FileEntry] = None
        for idx in indexes:
            if idx.column() != 0:
                continue
            entry = idx.data(ROLE_ENTRY)
            if isinstance(entry, FileEntry):
                s = str(entry.path)
                if s not in seen:
                    seen.add(s)
                    paths.append(entry.path)
                    if first_entry is None:
                        first_entry = entry
        if not paths:
            return
        drag = QDrag(self)
        drag.setMimeData(make_uri_mime_data(paths))
        if first_entry is not None:
            drag.setPixmap(category_icon(first_entry.category, size=36).pixmap(36, 36))
            drag.setHotSpot(QPoint(18, 18))
        drag.exec(
            Qt.DropAction.CopyAction | Qt.DropAction.MoveAction | Qt.DropAction.LinkAction,
            Qt.DropAction.MoveAction,
        )


class _DraggableTreeView(QTreeView):
    """QTreeView subclass guaranteeing reliable multi-row QDrag URI initiation."""

    def startDrag(self, supportedActions) -> None:  # noqa: N802
        indexes = self.selectedIndexes()
        if not indexes:
            return
        seen: set[str] = set()
        paths: list[Path] = []
        first_entry: Optional[FileEntry] = None
        for idx in indexes:
            if idx.column() != 0:
                continue
            entry = idx.data(ROLE_ENTRY)
            if isinstance(entry, FileEntry):
                s = str(entry.path)
                if s not in seen:
                    seen.add(s)
                    paths.append(entry.path)
                    if first_entry is None:
                        first_entry = entry
        if not paths:
            return
        drag = QDrag(self)
        drag.setMimeData(make_uri_mime_data(paths))
        if first_entry is not None:
            drag.setPixmap(category_icon(first_entry.category, size=24).pixmap(24, 24))
            drag.setHotSpot(QPoint(12, 12))
        drag.exec(
            Qt.DropAction.CopyAction | Qt.DropAction.MoveAction | Qt.DropAction.LinkAction,
            Qt.DropAction.MoveAction,
        )


class _ColumnListWidget(QListWidget):
    """Miller-column QListWidget exporting dragged FileEntries as text/uri-list."""

    def __init__(self, directory: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.directory = directory

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list"]

    def mimeData(self, items: list[QListWidgetItem]):
        paths = [it.data(ROLE_ENTRY).path for it in items if isinstance(it.data(ROLE_ENTRY), FileEntry)]
        return make_uri_mime_data(paths)


class _DraggableTreeWidget(QTreeWidget):
    """Tree view QTreeWidget exporting dragged FileEntries as text/uri-list."""

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list"]

    def mimeData(self, items: list[QTreeWidgetItem]):
        paths = [it.data(0, ROLE_ENTRY).path for it in items if isinstance(it.data(0, ROLE_ENTRY), FileEntry)]
        return make_uri_mime_data(paths)
