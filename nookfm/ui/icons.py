"""Icons for folders and file categories, drawn here or loaded from an icon pack.

The built-in icons are vector-drawn. A user icon pack is a plain folder of SVG
or PNG files dropped into the pack directory; files are matched to a category by
name (``folder.svg``, ``image.png``, ``file-text.svg``, ``file-text.png``...) and
anything the pack does not provide falls back to the built-in icon, so a partial
pack still works.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

BUILTIN_PACK = "builtin"
ICON_SUFFIXES = (".svg", ".png")

# Category names used across the app, plus the aliases a pack may use instead.
CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "folder": ("folder", "folder-closed", "inode-directory", "places-folder"),
    "image": ("image", "image-x-generic", "photo", "picture"),
    "video": ("video", "video-x-generic", "film", "movie"),
    "audio": ("audio", "audio-x-generic", "music", "sound"),
    "pdf": ("pdf", "application-pdf", "document-pdf"),
    "archive": ("archive", "package-x-generic", "zip", "compressed"),
    "text": ("text", "text-x-generic", "document", "document-text", "code"),
    "code": ("text-x-script", "text-x-generic", "application-x-javascript", "code", "source"),
    "spreadsheet": ("spreadsheet", "x-office-spreadsheet", "table"),
    "presentation": ("presentation", "x-office-presentation", "slides"),
    "executable": ("executable", "application-x-executable", "application"),
    "gif": ("image-gif", "gif", "image"),
    "file": ("file", "unknown", "text-x-generic", "empty"),
}

_theme: dict[str, Any] = {
    "enabled": False,
    "pack_dir": None,
    "use_for_folders": True,
    "use_for_file_types": True,
    "name": BUILTIN_PACK,
}
_pack_cache: dict[tuple[str, int], Optional[QIcon]] = {}


def default_pack_dir() -> Path:
    """Where packs live unless the settings say otherwise."""
    return Path.home() / ".local" / "share" / "nookfm" / "icons"


def bundled_pack_dir() -> Path:
    """Icon packs that ship with NookFM."""
    return Path(__file__).resolve().parents[1] / "resources" / "icon-packs"


def pack_roots() -> list[Path]:
    """Where packs are looked for: the user's folder first, then the bundled ones."""
    roots: list[Path] = []
    user_root = _theme.get("root")
    if user_root:
        roots.append(Path(str(user_root)))
    bundled = bundled_pack_dir()
    if bundled not in roots:
        roots.append(bundled)
    return roots


def resolve_pack_folder(name: str, root: Path | str | None = None) -> Optional[Path]:
    """Find a pack by name across the user folder and the bundled packs."""
    if not name or name == BUILTIN_PACK:
        return None
    if root:
        candidate = Path(root) / name
        if candidate.is_dir():
            return candidate
    for base in pack_roots():
        candidate = base / name
        if candidate.is_dir():
            return candidate
    return None


def _is_icon_folder(path: Path) -> bool:
    try:
        if (path / "index.theme").is_file():
            return True
        for child in path.rglob("*"):
            if child.suffix.lower() in ICON_SUFFIXES and child.is_file():
                return True
    except OSError:
        return False
    return False


def pack_display_name(folder: Path | str) -> str:
    """The Name= line from a freedesktop index.theme, or the folder name."""
    folder = Path(folder)
    try:
        for line in (folder / "index.theme").read_text(encoding="utf-8").splitlines():
            if line.strip().lower().startswith("name="):
                return line.split("=", 1)[1].strip() or folder.name
    except OSError:
        pass
    return folder.name


def list_icon_packs(root: Path | str | None = None) -> list[str]:
    """Every folder in the pack directory is a pack. Returns sorted names."""
    bases = [Path(root)] if root else pack_roots()
    names: list[str] = []
    for base in bases:
        if not base.is_dir():
            continue
        try:
            for child in base.iterdir():
                if child.is_dir() and child.name not in names and _is_icon_folder(child):
                    names.append(child.name)
        except OSError:
            continue
    return sorted(names)


def configure_theme(
    pack_dir: Path | str | None = None,
    *,
    name: str = BUILTIN_PACK,
    use_for_folders: bool = True,
    use_for_file_types: bool = True,
) -> None:
    """Point the icon lookup at a pack folder, or back at the built-in icons."""
    root = Path(pack_dir) if pack_dir else default_pack_dir()
    name = str(name or BUILTIN_PACK)
    if name == BUILTIN_PACK:
        folder = root
    else:
        folder = resolve_pack_folder(name, root) or (root / name)
    _theme["root"] = str(root)
    _theme["pack_dir"] = str(folder)
    _theme["name"] = name
    _theme["use_for_folders"] = bool(use_for_folders)
    _theme["use_for_file_types"] = bool(use_for_file_types)
    _theme["enabled"] = name != BUILTIN_PACK and folder.is_dir()
    _pack_cache.clear()
    category_icon.cache_clear()


def refresh_theme() -> None:
    """Forget cached pack icons (call after the pack folder changes on disk)."""
    _pack_cache.clear()
    _pack_index_cache.clear()
    category_icon.cache_clear()


def apply_from_config(config: Any) -> None:
    """Read the icons.* settings and apply them. Safe to call repeatedly."""
    try:
        pack = str(config.get("icons.pack", BUILTIN_PACK) or BUILTIN_PACK)
        pack_dir = str(config.get("icons.pack_dir", "") or "") or default_pack_dir()
        use_folders = bool(config.get("icons.use_for_folders", True))
        use_files = bool(config.get("icons.use_for_file_types", True))
    except Exception:
        return
    configure_theme(pack_dir, name=pack, use_for_folders=use_folders, use_for_file_types=use_files)


def named_icon(name: str, size: int = 20, fallbacks: Iterable[str] = ()) -> Optional[QIcon]:
    """An icon from the active pack by its freedesktop name (user-home, user-trash...)."""
    if not _theme["enabled"]:
        return None
    index = pack_icon_index(Path(str(_theme["pack_dir"])))
    for candidate in (name, *fallbacks):
        path = index.get(str(candidate).lower())
        if path is not None and path.is_file():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return None


def active_pack() -> dict[str, Any]:
    """Current theme state, for the settings page and diagnostics."""
    return dict(_theme)


def _pack_override_map(pack_dir: Path) -> dict[str, str]:
    """Optional theme.json: {"map": {"text": "document.svg"}} for unusual pack names."""
    try:
        data = json.loads((pack_dir / "theme.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    mapping = data.get("map") if isinstance(data, dict) else None
    if not isinstance(mapping, dict):
        return {}
    return {str(k): str(v) for k, v in mapping.items()}


def _candidate_names(category: str) -> list[str]:
    names = list(CATEGORY_ALIASES.get(category, (category,)))
    for base in list(names):
        names.extend([f"file-{base}", f"{base}-file"])
    return names


_pack_index_cache: dict[str, dict[str, Path]] = {}


def pack_icon_index(folder: Path | str) -> dict[str, Path]:
    """Every icon in a pack, keyed by file stem, freedesktop layout included.

    A pack may be a flat folder of files, or a freedesktop theme with
    ``scalable/<context>/name.svg`` (and symlink aliases). Scalable files win
    over fixed sizes, and shallow paths win over deep ones.
    """
    key = str(folder)
    cached = _pack_index_cache.get(key)
    if cached is not None:
        return cached
    index: dict[str, Path] = {}
    folder = Path(folder)
    try:
        files = [p for p in folder.rglob("*") if p.suffix.lower() in ICON_SUFFIXES]
    except OSError:
        files = []
    def rank(path: Path) -> tuple[int, int, int]:
        parts = path.parts
        # File-type packs keep real type icons under mimetypes; an app icon that
        # happens to share a name (apps/code.svg) must never win over it.
        context = 0 if "mimetypes" in parts else 1
        scalable = 0 if "scalable" in parts else 1
        return (context, scalable, len(parts))
    for path in sorted(files, key=rank):
        stem = path.stem.lower()
        if stem not in index:
            index[stem] = path
    _pack_index_cache[key] = index
    return index


def _pack_icon(category: str, size: int) -> Optional[QIcon]:
    if not _theme["enabled"]:
        return None
    if category == "folder" and not _theme["use_for_folders"]:
        return None
    if category != "folder" and not _theme["use_for_file_types"]:
        return None
    key = (category, int(size))
    if key in _pack_cache:
        return _pack_cache[key]

    pack_dir = Path(str(_theme["pack_dir"]))
    icon: Optional[QIcon] = None
    overrides = _pack_override_map(pack_dir)
    wanted: Iterable[str] = [overrides[category]] if category in overrides else _candidate_names(category)
    index = pack_icon_index(pack_dir)
    try:
        for name in wanted:
            stem = Path(name).stem.lower() if name.lower().endswith(ICON_SUFFIXES) else name.lower()
            candidate = index.get(stem)
            if candidate is not None and candidate.is_file():
                loaded = QIcon(str(candidate))
                if not loaded.isNull():
                    icon = loaded
                    break
    except OSError:
        icon = None
    _pack_cache[key] = icon
    return icon


@lru_cache(maxsize=64)
def category_icon(category: str, accent_hex: str = "#38bdf8", is_dark: bool = True, size: int = 48) -> QIcon:
    pack_icon = _pack_icon(category, size)
    if pack_icon is not None:
        return pack_icon
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    accent = QColor(accent_hex)
    fg = QColor("#e2e8f0" if is_dark else "#1e293b")
    muted = QColor("#64748b" if is_dark else "#94a3b8")
    card_bg = QColor("#1f2937" if is_dark else "#ffffff")

    if category == "folder":
        tab = QPainterPath()
        w, h = float(size), float(size)
        tab.moveTo(w * 0.10, h * 0.28)
        tab.lineTo(w * 0.10, h * 0.22)
        tab.quadTo(w * 0.10, h * 0.17, w * 0.16, h * 0.17)
        tab.lineTo(w * 0.38, h * 0.17)
        tab.lineTo(w * 0.45, h * 0.25)
        tab.lineTo(w * 0.84, h * 0.25)
        tab.quadTo(w * 0.90, h * 0.25, w * 0.90, h * 0.31)
        tab.lineTo(w * 0.90, h * 0.78)
        tab.quadTo(w * 0.90, h * 0.84, w * 0.84, h * 0.84)
        tab.lineTo(w * 0.16, h * 0.84)
        tab.quadTo(w * 0.10, h * 0.84, w * 0.10, h * 0.78)
        tab.closeSubpath()

        body_col = QColor(accent)
        body_col.setAlpha(210)
        p.setPen(QPen(accent.lighter(120), max(1.0, size * 0.03)))
        p.setBrush(body_col)
        p.drawPath(tab)

        # Subtle inner highlight line
        p.setPen(QPen(QColor(255, 255, 255, 65), max(1.0, size * 0.025)))
        p.drawLine(QPointF(w * 0.14, h * 0.33), QPointF(w * 0.86, h * 0.33))
    else:
        w, h = float(size), float(size)
        rect = QRectF(w * 0.18, h * 0.10, w * 0.64, h * 0.80)
        p.setPen(QPen(muted, max(1.0, size * 0.03)))
        p.setBrush(card_bg)
        p.drawRoundedRect(rect, size * 0.10, size * 0.10)

        badge_colors = {
            "image": "#34d399",
            "video": "#a78bfa",
            "audio": "#f472b6",
            "pdf": "#f87171",
            "archive": "#fbbf24",
            "text": "#60a5fa",
            "file": "#94a3b8",
        }
        badge = QColor(badge_colors.get(category, "#94a3b8"))
        strip = QRectF(w * 0.26, h * 0.22, w * 0.48, h * 0.18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(badge)
        p.drawRoundedRect(strip, size * 0.04, size * 0.04)

        p.setPen(QPen(fg, max(1.0, size * 0.03)))
        p.drawLine(QPointF(w * 0.28, h * 0.54), QPointF(w * 0.72, h * 0.54))
        p.drawLine(QPointF(w * 0.28, h * 0.66), QPointF(w * 0.64, h * 0.66))
        p.drawLine(QPointF(w * 0.28, h * 0.78), QPointF(w * 0.52, h * 0.78))

    p.end()
    return QIcon(pix)


# Interface actions that should take a pack icon when the active pack has one.
# Each entry is the internal symbol name and the freedesktop names to try, in order.
ACTION_ICONS: dict[str, tuple[str, ...]] = {
    "back": ("go-previous", "go-back"),
    "forward": ("go-next", "go-forward"),
    "up": ("go-up", "go-parent"),
    "home": ("go-home", "user-home"),
    "refresh": ("view-refresh", "go-refresh"),
    "search": ("edit-find", "system-search"),
    "edit_location": ("edit-rename", "document-edit"),
    "grid": ("view-grid", "view-grid-symbolic"),
    "list": ("view-list-details", "view-list"),
    "compact": ("view-compact", "view-list"),
    "gallery": ("view-media", "image-x-generic"),
    "media": ("view-media", "video-x-generic"),
    "column": ("view-column", "view-list"),
    "tree": ("view-tree", "view-list"),
    "split": ("split-view", "view-dual-pane"),
    "hidden": ("view-hidden", "show-hidden"),
    "inspector": ("sidebar-right", "view-sidebar"),
    "zoxide": ("folder-jump", "folder-saved-search"),
    "convert": ("convert", "document-send"),
    "batch": ("batch", "document-multiple"),
    "hotkeys": ("help-browser", "preferences-desktop-keyboard"),
    "settings": ("preferences-system", "emblem-system"),
    "more": ("view-more", "open-menu"),
    "tags": ("tag", "tag-symbolic"),
    "tagged_folder": ("folder-tag",),
    "starred": ("starred", "emblem-favorite"),
    "unstarred": ("non-starred", "emblem-favorite"),
    "recent": ("document-open-recent", "folder-recent"),
    "trash": ("user-trash", "user-trash-full"),
    "play": ("media-playback-start", "media-playback-start-symbolic"),
    "pause": ("media-playback-pause", "media-playback-pause-symbolic"),
    "stop": ("media-playback-stop", "media-playback-stop-symbolic"),
    "next": ("media-skip-forward", "media-seek-forward"),
    "prev": ("media-skip-backward", "media-seek-backward"),
    "seek_forward": ("media-seek-forward",),
    "seek_backward": ("media-seek-backward",),
    "volume": ("audio-volume-high",),
    "mute": ("audio-volume-muted",),
    "loop": ("media-playlist-repeat",),
    "shuffle": ("media-playlist-shuffle",),
    "queue": ("media-queue", "view-media-playlist"),
    "fullscreen": ("view-fullscreen",),
    "restore": ("view-restore", "view-fullscreen"),
    "eject": ("media-eject",),
    "link": ("emblem-symbolic-link", "internet-web-browser"),
    "web": ("internet-web-browser", "applications-internet"),
    "git_branch": ("git-branch",),
    "git_commit": ("git-commit",),
    "git_modified": ("git-modified",),
    "git_added": ("git-added",),
    "git_deleted": ("git-deleted",),
}


def action_icon(name: str, size: int = 20) -> Optional[QIcon]:
    """The pack's icon for an interface action, or None when the pack has none.

    Callers fall back to the Nerd Font glyph or the plain word, so a partial pack
    still renders everywhere.
    """
    names = ACTION_ICONS.get(name, ())
    if not names:
        return None
    return named_icon(names[0], size, names[1:])
