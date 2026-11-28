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
    "code": ("code", "text-x-script", "source"),
    "spreadsheet": ("spreadsheet", "x-office-spreadsheet", "table"),
    "presentation": ("presentation", "x-office-presentation", "slides"),
    "executable": ("executable", "application-x-executable", "application"),
    "gif": ("gif", "image"),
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


def list_icon_packs(root: Path | str | None = None) -> list[str]:
    """Every folder in the pack directory is a pack. Returns sorted names."""
    base = Path(root) if root else Path(str(_theme.get("root") or default_pack_dir()))
    if not base.is_dir():
        return []
    names = []
    for child in base.iterdir():
        try:
            if child.is_dir() and any(f.suffix.lower() in ICON_SUFFIXES for f in child.iterdir() if f.is_file()):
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
    folder = root if name == BUILTIN_PACK else root / name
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
    try:
        for name in wanted:
            for suffix in ICON_SUFFIXES:
                candidate = pack_dir / (name if name.lower().endswith(ICON_SUFFIXES) else name + suffix)
                if candidate.is_file():
                    loaded = QIcon(str(candidate))
                    if not loaded.isNull():
                        icon = loaded
                        break
            if icon is not None:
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
