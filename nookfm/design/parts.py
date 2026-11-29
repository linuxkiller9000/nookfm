"""Per-part interface styles: the Hearth look, or today's classic look, mixed freely.

Every major part of the window reads its own key, so a person can take the new
toolbar and keep the classic sidebar, or switch everything at once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

ATLAS = "atlas"
CLASSIC = "classic"


@dataclass(frozen=True)
class Look:
    """One interface look. Adding a look here makes it selectable everywhere."""

    look_id: str
    label: str
    description: str = ""


LOOKS: list[Look] = [
    Look(CLASSIC, "Classic", "The interface as it has been: dense rows, boxed panels."),
    Look(ATLAS, "Hearth", "Calm and spacious: hairline borders, taller rows, air between groups."),
]


def register_look(look: Look) -> None:
    """Add a look at runtime (a plugin or a later milestone can call this)."""
    if any(existing.look_id == look.look_id for existing in LOOKS):
        LOOKS[:] = [look if existing.look_id == look.look_id else existing for existing in LOOKS]
        return
    LOOKS.append(look)


def look_ids() -> list[str]:
    return [look.look_id for look in LOOKS]


def look_label(look_id: str) -> str:
    for look in LOOKS:
        if look.look_id == look_id:
            return look.label
    return look_id


def look_choices() -> list[tuple[str, str]]:
    """(id, label) pairs for a dropdown, in registry order."""
    return [(look.look_id, look.label) for look in LOOKS]

# part id -> label shown in Settings
PARTS: tuple[tuple[str, str], ...] = (
    ("toolbar", "Toolbar"),
    ("sidebar", "Sidebar"),
    ("files", "File list and grid"),
    ("inspector", "Right panel"),
    ("statusbar", "Status bar"),
    ("dialogs", "Dialogs"),
    ("media", "Media player"),
    ("musicbar", "Music bar"),
    ("terminal", "Terminal"),
    ("settings", "Settings window"),
)
PART_IDS = tuple(part for part, _label in PARTS)
LABELS = dict(PARTS)

# The Hearth spacing and type scale, in one place so parts stay consistent.
ATLAS_METRICS = {
    "unit": 4,
    "row_height": 34,
    "card_height": 96,
    "gutter": 16,
    "panel_gap": 12,
    "radius": 10,
    "card_radius": 8,
    "topbar_height": 44,
    "sidebar_row": 30,
    "body_pt": 10.0,
    "secondary_pt": 9.0,
    "label_pt": 8.0,
    "label_tracking": "0.06em",
    "hairline": 1,
}

ATLAS_COLORS = {
    "window": "#fbfbfa",
    "surface": "#ffffff",
    "sidebar": "#f4f3f1",
    "hairline": "#e6e4df",
    "text": "#1d1d1f",
    "secondary": "#6b6b70",
    "muted": "#9a9aa0",
    "hover": "#f0efec",
    "selected": "#e8e6e1",
    "accent": "#2f6fed",
    "shadow": "rgba(0, 0, 0, 0.08)",
}

ATLAS_COLORS_DARK = {
    "window": "#151514",
    "surface": "#1c1c1b",
    "sidebar": "#181817",
    "hairline": "#2c2c2a",
    "text": "#f2f1ee",
    "secondary": "#a8a7a2",
    "muted": "#7b7a76",
    "hover": "#242422",
    "selected": "#2e2e2b",
    "accent": "#6f9bff",
    "shadow": "rgba(0, 0, 0, 0.5)",
}


def part_style(config: Any, part: str) -> str:
    """The look id chosen for one part; unknown parts and unknown looks fall back to Classic."""
    if part not in PART_IDS:
        return CLASSIC
    styles = config.get("appearance.part_styles", {}) or {}
    value = str(styles.get(part, CLASSIC) or CLASSIC).lower()
    return value if value in look_ids() else CLASSIC


def is_atlas(config: Any, part: str) -> bool:
    return part_style(config, part) == ATLAS


def style_map(config: Any) -> dict[str, str]:
    return {part: part_style(config, part) for part in PART_IDS}


def set_part_style(config: Any, part: str, style: str) -> None:
    if part not in PART_IDS:
        return
    styles = dict(config.get("appearance.part_styles", {}) or {})
    chosen = str(style).lower()
    styles[part] = chosen if chosen in look_ids() else CLASSIC
    config.set("appearance.part_styles", styles)
    config.set("appearance.ui_style", overall_style(config))


def set_all_parts(config: Any, style: str) -> None:
    """The master switch: every part at once."""
    chosen = str(style).lower()
    target = chosen if chosen in look_ids() else CLASSIC
    config.set("appearance.part_styles", {part: target for part in PART_IDS})
    config.set("appearance.ui_style", target)


def overall_style(config: Any) -> str:
    """The one look every part uses, or "mixed" when parts differ."""
    styles = set(style_map(config).values())
    if len(styles) == 1:
        return next(iter(styles))
    return "mixed"


def atlas_count(config: Any) -> int:
    return sum(1 for part in PART_IDS if is_atlas(config, part))


def theme_is_dark(config: Any) -> bool:
    """Whether the active theme is a dark one, so the Hearth look can match it."""
    name = str(config.get("appearance.theme", "Hearth Dark") or "Hearth Dark")
    custom = config.get("appearance.custom_themes", {}) or {}
    try:
        from nookfm.design.themes import PRESET_THEMES

        if name in custom:
            entry = custom[name] or {}
            colors = entry.get("colors") if isinstance(entry, dict) else None
            if isinstance(colors, dict) and "is_dark" in colors:
                return bool(colors["is_dark"])
        preset = PRESET_THEMES.get(name)
        if preset is not None:
            return bool(preset.colors.is_dark)
    except Exception:
        pass
    window = str(config.get("appearance.bg_color", "") or "")
    if window.startswith("#") and len(window) in (7, 4):
        try:
            text = window[1:]
            if len(text) == 3:
                text = "".join(ch * 2 for ch in text)
            r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
            return (0.299 * r + 0.587 * g + 0.114 * b) < 128
        except Exception:
            pass
    return True


def atlas_qss_for(config: Any, part: str) -> str:
    """The Hearth fragment for one part, matched to the light or dark theme in use."""
    return atlas_qss(part, theme_is_dark(config))


def tint_icon(icon: Any, color: str, size: int = 20) -> Any:
    """Recolor a pack icon to one color, so it stays legible on any surface."""
    if icon is None:
        return icon
    try:
        if icon.isNull():
            return icon
        from PySide6.QtCore import QSize, Qt
        from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

        source = icon.pixmap(QSize(size, size))
        if source.isNull():
            return icon
        tinted = QPixmap(source.size())
        tinted.fill(Qt.transparent)
        painter = QPainter(tinted)
        try:
            painter.drawPixmap(0, 0, source)
            enum = QPainter.CompositionMode
            mode = getattr(enum, "SourceIn", None) or getattr(enum, "CompositionMode_SourceIn")
            painter.setCompositionMode(mode)
            painter.fillRect(tinted.rect(), QColor(color))
        finally:
            painter.end()
        return QIcon(tinted)
    except Exception:
        return icon


def apply_dialog_look(config: Any, dialog: Any) -> None:
    """Style one dialog for its look; Classic dialogs keep the theme's own styling."""
    try:
        from PySide6.QtWidgets import QDialog
    except Exception:
        return
    if not isinstance(dialog, QDialog):
        return
    if part_style(config, "dialogs") != ATLAS:
        return
    dialog.setStyleSheet(atlas_qss_for(config, "dialogs"))


def apply_settings_look(config: Any, window: Any) -> None:
    """Style the settings window for its look; Classic keeps the theme's own styling.

    The settings window is a dialog too, so it gets the dialog surface plus its own
    navigation and group rules, and it marks itself so the dialog hook leaves it alone.
    """
    try:
        from PySide6.QtWidgets import QDialog
    except Exception:
        return
    if not isinstance(window, QDialog):
        return
    if part_style(config, "settings") != ATLAS:
        return
    window.setStyleSheet(atlas_qss_for(config, "dialogs") + atlas_qss_for(config, "settings"))
    window.setProperty("_nookfm_dialog_look", True)


def set_style_if_changed(widget: Any, sheet: str) -> None:
    """Apply a stylesheet only when it actually changed; Qt re-parses on every set."""
    try:
        if widget.styleSheet() != sheet:
            widget.setStyleSheet(sheet)
    except Exception:
        try:
            widget.setStyleSheet(sheet)
        except Exception:
            pass


def atlas_qss(part: str, dark: bool = False) -> str:
    """The stylesheet fragment one Hearth part applies to itself."""
    colors = ATLAS_COLORS_DARK if dark else ATLAS_COLORS
    m = ATLAS_METRICS
    if part == "toolbar":
        return f"""
        QFrame#TopBar {{ background: {colors['surface']}; border-bottom: 1px solid {colors['hairline']}; }}
        QFrame#TopBar QLabel {{ color: {colors['secondary']}; background: transparent; }}
        QFrame#TopBar QToolButton, QFrame#TopBar QPushButton {{
            padding: 4px 8px; border-radius: {m['radius'] - 2}px; color: {colors['text']};
            background: transparent; border: none;
        }}
        QFrame#TopBar QToolButton:hover, QFrame#TopBar QPushButton:hover {{
            background: {colors['hover']}; color: {colors['text']};
        }}
        QFrame#TopBar QToolButton:pressed, QFrame#TopBar QPushButton:pressed {{
            background: {colors['hairline']};
        }}
        QFrame#TopBar QToolButton:checked, QFrame#TopBar QPushButton:checked {{
            background: {colors['selected']}; color: {colors['text']};
        }}
        QFrame#TopBar QToolButton#PaletteButton {{
            border: 1px solid {colors['hairline']}; color: {colors['secondary']};
            padding: 3px 10px; font-size: {m['secondary_pt']}pt;
        }}
        QFrame#TopBar QToolButton#PaletteButton:hover {{
            color: {colors['text']}; border-color: {colors['muted']}; background: {colors['hover']};
        }}
        QFrame#TopBar QLineEdit {{
            background: {colors['window']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 2}px; padding: 5px 10px; color: {colors['text']};
            selection-background-color: {colors['selected']};
        }}
        """
    if part == "sidebar":
        return f"""
        QFrame#Sidebar {{ background: {colors['sidebar']}; border: none; border-right: 1px solid {colors['hairline']}; }}
        QFrame#Sidebar QScrollArea, QFrame#Sidebar QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
        QFrame#Sidebar QLabel {{ color: {colors['secondary']}; background: transparent; }}
        QFrame#Sidebar QLabel#MutedLabel {{ color: {colors['muted']}; }}
        QFrame#Sidebar QPushButton, QFrame#Sidebar QToolButton {{
            text-align: left; padding: 6px 10px; border-radius: {m['radius'] - 2}px;
            color: {colors['text']}; background: transparent; border: none;
            min-height: {m['sidebar_row'] - 12}px;
        }}
        QFrame#Sidebar QPushButton:hover, QFrame#Sidebar QToolButton:hover {{ background: {colors['hover']}; }}
        QFrame#Sidebar QPushButton:pressed, QFrame#Sidebar QToolButton:pressed {{ background: {colors['hairline']}; }}
        QFrame#Sidebar QPushButton:checked, QFrame#Sidebar QToolButton:checked {{
            background: {colors['selected']}; font-weight: 600;
        }}
        QFrame#Sidebar QPushButton[current="true"] {{ background: {colors['selected']}; font-weight: 600; }}
        QFrame#Sidebar QPushButton:disabled {{ color: {colors['muted']}; }}
        QFrame#Sidebar QListWidget {{ background: transparent; border: none; outline: none; }}
        QFrame#Sidebar QListWidget::item {{
            padding: 4px 6px; border-radius: {m['card_radius']}px; color: {colors['text']};
        }}
        QFrame#Sidebar QListWidget::item:hover {{ background: {colors['hover']}; }}
        QFrame#Sidebar QListWidget::item:selected {{ background: {colors['selected']}; color: {colors['text']}; }}
        QFrame#Sidebar QLineEdit {{
            background: {colors['surface']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 2}px; padding: 4px 8px; color: {colors['text']};
        }}
        """
    if part == "files":
        return f"""
        QWidget#FileArea {{ background: {colors['surface']}; border: none; }}
        QWidget#FileArea QTreeView, QWidget#FileArea QListView, QWidget#FileArea QListWidget {{
            background: {colors['surface']}; border: none; outline: 0; padding: 6px;
            alternate-background-color: {colors['surface']};
        }}
        QWidget#FileArea QTreeView:focus, QWidget#FileArea QListView:focus {{
            border: none; outline: 0;
        }}
        QTreeView#FileList::item {{ min-height: {m['row_height'] - 8}px; padding: 4px 8px; border: none; }}
        QTreeView#FileList::item:hover, QListView#FileGrid::item:hover, QListView#CompactList::item:hover {{
            background: {colors['hover']};
        }}
        QTreeView#FileList::item:selected {{
            background: {colors['selected']}; color: {colors['text']};
        }}
        QListView#CompactList::item:selected {{
            background: {colors['selected']}; color: {colors['text']};
            border-radius: {m['card_radius']}px;
        }}
        QListView#FileGrid::item {{ padding: 6px; border-radius: {m['card_radius']}px; }}
        QListView#FileGrid::item:selected {{ background: {colors['selected']}; color: {colors['text']}; }}
        QWidget#FileArea QHeaderView {{ background: {colors['surface']}; border: none; }}
        QWidget#FileArea QHeaderView::section {{
            background: {colors['surface']}; color: {colors['secondary']};
            border: none; border-bottom: 1px solid {colors['hairline']}; padding: 7px 8px;
            font-weight: 600;
        }}
        QWidget#FileArea QHeaderView::section:hover {{ background: {colors['hover']}; color: {colors['text']}; }}
        QWidget#FileArea QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
        QWidget#FileArea QScrollBar::handle:vertical {{
            background: {colors['hairline']}; border-radius: 5px; min-height: 30px;
        }}
        QWidget#FileArea QScrollBar::handle:vertical:hover {{ background: {colors['muted']}; }}
        QWidget#FileArea QScrollBar::add-line:vertical, QWidget#FileArea QScrollBar::sub-line:vertical {{
            height: 0;
        }}
        QWidget#FileArea QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
        QWidget#FileArea QScrollBar::handle:horizontal {{
            background: {colors['hairline']}; border-radius: 5px; min-width: 30px;
        }}
        QWidget#FileArea QScrollBar::add-line:horizontal, QWidget#FileArea QScrollBar::sub-line:horizontal {{
            width: 0;
        }}
        """
    if part == "inspector":
        return f"""
        QFrame#Inspector {{ background: {colors['sidebar']}; border: none; border-left: 1px solid {colors['hairline']}; }}
        QFrame#Inspector QScrollArea, QFrame#Inspector QScrollArea > QWidget > QWidget {{
            background: transparent; border: none;
        }}
        QFrame#Inspector QTabWidget::pane {{ border: none; background: transparent; }}
        QFrame#Inspector QTabBar {{ background: transparent; }}
        QFrame#Inspector QTabBar::tab {{
            background: transparent; color: {colors['secondary']}; border: none;
            border-bottom: 2px solid transparent; padding: 7px 12px;
        }}
        QFrame#Inspector QTabBar::tab:hover {{ color: {colors['text']}; }}
        QFrame#Inspector QTabBar::tab:selected {{
            color: {colors['text']}; border-bottom: 2px solid {colors['accent']};
        }}
        QFrame#Inspector QFrame#Card {{
            background: {colors['window']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius']}px;
        }}
        QFrame#Inspector QLabel {{ color: {colors['text']}; background: transparent; }}
        QFrame#Inspector QLabel#SecondaryLabel {{ color: {colors['secondary']}; }}
        QFrame#Inspector QLabel#MutedLabel {{ color: {colors['muted']}; }}
        QFrame#Inspector QPushButton, QFrame#Inspector QToolButton {{
            text-align: center; padding: 6px 10px; border-radius: {m['radius'] - 2}px;
            color: {colors['text']}; background: transparent; border: none;
        }}
        QFrame#Inspector QPushButton:hover, QFrame#Inspector QToolButton:hover {{ background: {colors['hover']}; }}
        QFrame#Inspector QPushButton:pressed, QFrame#Inspector QToolButton:pressed {{ background: {colors['hairline']}; }}
        QFrame#Inspector QPushButton:disabled, QFrame#Inspector QToolButton:disabled {{ color: {colors['muted']}; }}
        QFrame#Inspector QPlainTextEdit, QFrame#Inspector QTextBrowser {{
            background: {colors['window']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 2}px; color: {colors['text']};
        }}
        QFrame#Inspector QLineEdit {{
            background: {colors['window']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 2}px; padding: 4px 8px; color: {colors['text']};
        }}
        """
    if part == "statusbar":
        return f"""
        QStatusBar {{ background: {colors['window']}; border-top: 1px solid {colors['hairline']};
            color: {colors['secondary']}; font-size: {m['secondary_pt']}pt; }}
        QStatusBar::item {{ border: none; }}
        QFrame#StatusBar {{ background: {colors['window']}; border: none;
            border-top: 1px solid {colors['hairline']}; min-height: 24px; }}
        QFrame#StatusBar QLabel {{ background: transparent; color: {colors['secondary']};
            font-size: {m['secondary_pt']}pt; }}
        QFrame#StatusBar QLabel#SecondaryLabel {{ color: {colors['secondary']}; }}
        QFrame#StatusBar QToolButton, QFrame#StatusBar QPushButton {{
            background: transparent; border: none; color: {colors['secondary']};
            padding: 2px 6px; border-radius: {m['radius'] - 4}px;
        }}
        QFrame#StatusBar QToolButton:hover, QFrame#StatusBar QPushButton:hover {{
            background: {colors['hover']}; color: {colors['text']};
        }}
        """
    if part == "dialogs":
        return f"""
        QDialog {{ background: {colors['window']}; }}
        QDialog QLabel {{ color: {colors['text']}; background: transparent; }}
        QDialog QLabel#MutedLabel {{ color: {colors['muted']}; }}
        QDialog QLabel#SecondaryLabel {{ color: {colors['secondary']}; }}
        QDialog QGroupBox {{
            border: 1px solid {colors['hairline']}; border-radius: {m['radius']}px;
            margin-top: 14px; padding: 10px;
        }}
        QDialog QGroupBox::title {{
            subcontrol-origin: margin; left: 10px; padding: 0 4px;
            color: {colors['muted']}; font-weight: 600;
        }}
        QDialog QTabWidget::pane {{ border: 1px solid {colors['hairline']}; border-radius: {m['radius'] - 2}px; }}
        QDialog QTabBar::tab {{
            background: transparent; color: {colors['secondary']}; border: none;
            border-bottom: 2px solid transparent; padding: 6px 12px;
        }}
        QDialog QTabBar::tab:selected {{ color: {colors['text']}; border-bottom: 2px solid {colors['accent']}; }}
        QDialog QLineEdit, QDialog QComboBox, QDialog QSpinBox, QDialog QDoubleSpinBox,
        QDialog QPlainTextEdit, QDialog QTextEdit, QDialog QTextBrowser {{
            background: {colors['surface']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 4}px; padding: 5px 8px; color: {colors['text']};
        }}
        QDialog QLineEdit:focus, QDialog QComboBox:focus, QDialog QPlainTextEdit:focus, QDialog QTextEdit:focus {{
            border: 1px solid {colors['accent']};
        }}
        QDialog QComboBox QAbstractItemView {{
            background: {colors['surface']}; color: {colors['text']};
            border: 1px solid {colors['hairline']}; selection-background-color: {colors['selected']};
        }}
        QDialog QListWidget, QDialog QListView, QDialog QTreeView, QDialog QTreeWidget {{
            background: {colors['surface']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 2}px; color: {colors['text']}; outline: 0;
        }}
        QDialog QListWidget::item:hover, QDialog QListView::item:hover {{ background: {colors['hover']}; }}
        QDialog QListWidget::item:selected, QDialog QListView::item:selected {{
            background: {colors['selected']}; color: {colors['text']};
        }}
        QDialog QPushButton, QDialog QToolButton {{
            padding: 6px 12px; border-radius: {m['radius'] - 4}px; color: {colors['text']};
            background: transparent; border: none;
        }}
        QDialog QPushButton:hover, QDialog QToolButton:hover {{ background: {colors['hover']}; }}
        QDialog QPushButton:pressed, QDialog QToolButton:pressed {{ background: {colors['hairline']}; }}
        QDialog QPushButton:disabled, QDialog QToolButton:disabled {{ color: {colors['muted']}; }}
        QDialog QPushButton#PrimaryButton {{
            background: {colors['accent']}; color: #ffffff; font-weight: 600;
            padding: 6px 14px; border-radius: {m['radius'] - 4}px; border: none;
        }}
        QDialog QPushButton#PrimaryButton:hover {{ background: {colors['accent']}; opacity: 0.92; }}
        QDialog QPushButton#PrimaryButton:pressed {{ background: {colors['selected']}; }}
        QDialog QPushButton#PrimaryButton:disabled {{ background: {colors['hairline']}; color: {colors['muted']}; }}
        QDialog QDialogButtonBox QPushButton {{ min-width: 72px; }}
        QDialog QCheckBox, QDialog QRadioButton {{ color: {colors['text']}; background: transparent; }}
        QDialog QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
        QDialog QScrollBar::handle:vertical {{ background: {colors['hairline']}; border-radius: 5px; min-height: 30px; }}
        QDialog QScrollBar::add-line:vertical, QDialog QScrollBar::sub-line:vertical {{ height: 0; }}
        """
    if part == "media":
        return f"""
        QFrame#MediaPlayerCard {{ background: {colors['window']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius']}px; }}
        QFrame#MediaPlayerCard QLabel {{ color: {colors['text']}; background: transparent; }}
        QFrame#MediaPlayerCard QLabel#MutedLabel {{ color: {colors['muted']}; }}
        QFrame#MediaPlayerCard QLabel#SecondaryLabel {{ color: {colors['secondary']}; }}
        QFrame#MediaPlayerCard QPushButton, QFrame#MediaPlayerCard QToolButton {{
            background: transparent; border: none; color: {colors['text']};
            padding: 5px 9px; border-radius: {m['radius'] - 2}px;
        }}
        QFrame#MediaPlayerCard QPushButton:hover, QFrame#MediaPlayerCard QToolButton:hover {{
            background: {colors['hover']};
        }}
        QFrame#MediaPlayerCard QPushButton:pressed {{ background: {colors['hairline']}; }}
        QFrame#MediaPlayerCard QPushButton:disabled {{ color: {colors['muted']}; }}
        QFrame#MediaPlayerCard QPushButton:checked {{ background: {colors['selected']}; }}
        QFrame#MediaPlayerCard QPushButton#PrimaryButton {{
            background: {colors['accent']}; color: #ffffff; font-weight: 600;
            padding: 6px 14px; border-radius: {m['radius'] - 2}px;
        }}
        QFrame#MediaPlayerCard QPushButton#PrimaryButton:disabled {{
            background: {colors['hairline']}; color: {colors['muted']};
        }}
        QFrame#MediaPlayerCard QComboBox {{
            background: {colors['surface']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius'] - 4}px; padding: 4px 8px; color: {colors['text']};
        }}
        QFrame#MediaPlayerCard QSlider::groove:horizontal {{
            height: 6px; background: {colors['hover']}; border-radius: 3px;
        }}
        QFrame#MediaPlayerCard QSlider::sub-page:horizontal {{
            background: {colors['accent']}; border-radius: 3px;
        }}
        QFrame#MediaPlayerCard QSlider::handle:horizontal {{
            width: 14px; margin: -5px 0; border-radius: 7px;
            background: {colors['text']};
        }}
        """
    if part == "musicbar":
        return f"""
        QFrame#MusicBar {{ background: {colors['window']}; border: none; border-top: 1px solid {colors['hairline']}; }}
        QFrame#MusicBar QLabel {{ color: {colors['text']}; background: transparent; }}
        QFrame#MusicBar QLabel#MutedLabel {{ color: {colors['muted']}; }}
        QFrame#MusicBar QLabel#MusicBarTitle {{ font-weight: 600; }}
        QFrame#MusicBar QLabel#MusicBarCover {{
            background: {colors['surface']}; border: 1px solid {colors['hairline']};
            border-radius: {m['card_radius']}px;
        }}
        QFrame#MusicBar QPushButton#MusicBarButton {{
            background: transparent; border: none; border-radius: 15px; color: {colors['text']};
        }}
        QFrame#MusicBar QPushButton#MusicBarButton:hover {{ background: {colors['hover']}; }}
        QFrame#MusicBar QPushButton#MusicBarButton:pressed {{ background: {colors['hairline']}; }}
        QFrame#MusicBar QPushButton#MusicBarButton:checked {{
            background: {colors['selected']}; color: {colors['text']};
        }}
        QFrame#MusicBar QSlider::groove:horizontal {{
            height: 6px; background: {colors['hover']}; border-radius: 3px;
        }}
        QFrame#MusicBar QSlider::sub-page:horizontal {{ background: {colors['accent']}; border-radius: 3px; }}
        QFrame#MusicBar QSlider::handle:horizontal {{
            width: 14px; margin: -5px 0; border-radius: 7px; background: {colors['text']};
        }}
        """
    if part == "terminal":
        return f"""
        QFrame#TerminalPanel {{ background: {colors['window']}; border: none; border-top: 1px solid {colors['hairline']}; }}
        QFrame#TerminalPanel QLabel {{ color: {colors['text']}; background: transparent; }}
        QFrame#TerminalPanel QLabel#MutedLabel {{ color: {colors['muted']}; }}
        QFrame#TerminalPanel QLabel#MusicBarTitle {{ font-weight: 600; }}
        QFrame#TerminalPanel QPushButton {{
            background: transparent; border: none; color: {colors['secondary']};
            padding: 4px 10px; border-radius: {m['radius'] - 4}px;
        }}
        QFrame#TerminalPanel QPushButton:hover {{ background: {colors['hover']}; color: {colors['text']}; }}
        QFrame#TerminalPanel QPushButton:pressed {{ background: {colors['hairline']}; }}
        QFrame#TerminalPanel QPlainTextEdit#TerminalOutput {{
            background: {colors['surface']}; color: {colors['text']};
            border: 1px solid {colors['hairline']}; border-radius: {m['radius'] - 2}px;
            selection-background-color: {colors['selected']};
        }}
        QFrame#TerminalPanel QLineEdit#TerminalInput {{
            background: {colors['surface']}; color: {colors['text']};
            border: 1px solid {colors['hairline']}; border-radius: {m['radius'] - 4}px;
            padding: 6px 10px;
        }}
        QFrame#TerminalPanel QLineEdit#TerminalInput:focus {{ border: 1px solid {colors['accent']}; }}
        """
    if part == "settings":
        return f"""
        QFrame#SettingsSidebar {{ background: {colors['sidebar']}; border-right: 1px solid {colors['hairline']}; }}
        QListWidget#SettingsNav {{
            background: {colors['sidebar']}; border: 1px solid {colors['hairline']};
            border-radius: {m['radius']}px; padding: 6px; outline: 0;
        }}
        QListWidget#SettingsNav::item {{
            padding: 7px 10px; border-radius: {m['card_radius']}px; color: {colors['secondary']};
        }}
        QListWidget#SettingsNav::item:hover {{ background: {colors['hover']}; color: {colors['text']}; }}
        QListWidget#SettingsNav::item:selected {{
            background: {colors['selected']}; color: {colors['text']}; font-weight: 600;
        }}
        QLabel#PageTitle {{ color: {colors['text']}; font-weight: 700; }}
        QGroupBox {{ border: 1px solid {colors['hairline']}; border-radius: {m['radius']}px;
            margin-top: 14px; padding: 10px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px;
            color: {colors['muted']}; font-size: {m['label_pt']}pt; font-weight: 600; }}
        """
    return ""
