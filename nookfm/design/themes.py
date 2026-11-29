"""nice-l themes: 8 genuinely distinct presets, customization overrides, and QSS builder."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.design.tokens import (
    DENSITY_PROFILES,
    AnimationTokens,
    ColorTokens,
    DesignTokens,
    RadiusTokens,
    SpacingTokens,
    TypographyTokens,
)

logger = logging.getLogger(__name__)


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (56, 189, 248)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def _shift_hex(hex_color: str, delta: int) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    r = max(0, min(255, r + delta))
    g = max(0, min(255, g + delta))
    b = max(0, min(255, b + delta))
    return f"#{r:02x}{g:02x}{b:02x}"


# Names the themes had before v2.3.1. Saved settings, layouts and presets may still hold them.
THEME_ALIASES: dict[str, str] = {"Atlas Dark": "Hearth Dark", "Atlas Light": "Hearth Light"}


class _ThemeTable(dict):
    """Theme table that also answers to the old names, so saved choices keep working."""

    def __getitem__(self, key):
        return super().__getitem__(THEME_ALIASES.get(key, key))

    def get(self, key, default=None):
        return super().get(THEME_ALIASES.get(key, key), default)

    def __contains__(self, key) -> bool:
        return super().__contains__(THEME_ALIASES.get(key, key))


PRESET_THEMES: dict[str, DesignTokens] = _ThemeTable({
    "Nook Dark": DesignTokens(
        name="Nook Dark",
        description="Deep navy and graphite canvas with crisp cyan-blue accents.",
        colors=ColorTokens(
            bg_window="#0e131b",
            bg_sidebar="#121823",
            bg_surface="#151c28",
            bg_surface_alt="#192130",
            bg_elevated="#1d2638",
            bg_input="#101620",
            bg_hover="#202b3e",
            bg_selected="#1a3450",
            bg_selected_inactive="#1b2638",
            border_subtle="#232d40",
            border_strong="#32415c",
            border_focus="#38bdf8",
            text_primary="#e6edf7",
            text_secondary="#a9b7cc",
            text_muted="#8b9cb8",
            text_on_accent="#07111a",
            accent="#38bdf8",
            accent_hover="#5ccbff",
            accent_subtle="#17324a",
            success="#34d399",
            warning="#fbbf24",
            danger="#f87171",
            info="#60a5fa",
            shadow_color="rgba(0, 0, 0, 0.45)",
            is_dark=True,
        ),
        radii=RadiusTokens(sm=4, md=6, lg=8, xl=12),
        density="comfortable",
    ),
    "Nook Light": DesignTokens(
        name="Nook Light",
        description="Warm daylight paper palette with cobalt blue clarity.",
        colors=ColorTokens(
            bg_window="#f3f5f8",
            bg_sidebar="#eaeef4",
            bg_surface="#ffffff",
            bg_surface_alt="#f8fafc",
            bg_elevated="#ffffff",
            bg_input="#ffffff",
            bg_hover="#e4eaf2",
            bg_selected="#dbeafe",
            bg_selected_inactive="#e5e7eb",
            border_subtle="#d7dee8",
            border_strong="#b8c4d4",
            border_focus="#2563eb",
            text_primary="#141b26",
            text_secondary="#465468",
            text_muted="#79879b",
            text_on_accent="#ffffff",
            accent="#2563eb",
            accent_hover="#1d4ed8",
            accent_subtle="#dbeafe",
            success="#059669",
            warning="#d97706",
            danger="#dc2626",
            info="#0284c7",
            shadow_color="rgba(15, 23, 42, 0.12)",
            is_dark=False,
        ),
        radii=RadiusTokens(sm=4, md=6, lg=8, xl=12),
        density="comfortable",
    ),
    "Midnight": DesignTokens(
        name="Midnight",
        description="High-contrast obsidian surfaces with electric indigo-violet accents.",
        colors=ColorTokens(
            bg_window="#07080d",
            bg_sidebar="#0b0d14",
            bg_surface="#0f121b",
            bg_surface_alt="#131722",
            bg_elevated="#171c2b",
            bg_input="#0a0c12",
            bg_hover="#1b2133",
            bg_selected="#26214d",
            bg_selected_inactive="#181c29",
            border_subtle="#1d2233",
            border_strong="#2e3650",
            border_focus="#818cf8",
            text_primary="#eef2ff",
            text_secondary="#a5b0cc",
            text_muted="#8895b8",
            text_on_accent="#090915",
            accent="#818cf8",
            accent_hover="#a5b4fc",
            accent_subtle="#231f47",
            success="#2dd4bf",
            warning="#f59e0b",
            danger="#fb7185",
            info="#60a5fa",
            shadow_color="rgba(0, 0, 0, 0.65)",
            is_dark=True,
        ),
        radii=RadiusTokens(sm=5, md=8, lg=10, xl=14),
        density="comfortable",
    ),
    "Graphite": DesignTokens(
        name="Graphite",
        description="Neutral carbon-gray workstation theme with amber-copper highlights.",
        colors=ColorTokens(
            bg_window="#1c1d1f",
            bg_sidebar="#212225",
            bg_surface="#25272a",
            bg_surface_alt="#2a2c30",
            bg_elevated="#303237",
            bg_input="#191a1c",
            bg_hover="#34373d",
            bg_selected="#433827",
            bg_selected_inactive="#2f3136",
            border_subtle="#34363b",
            border_strong="#4a4d54",
            border_focus="#f59e0b",
            text_primary="#eceef0",
            text_secondary="#b3b7be",
            text_muted="#9ba0aa",
            text_on_accent="#1b1407",
            accent="#f59e0b",
            accent_hover="#fbbf24",
            accent_subtle="#3e311d",
            success="#4ade80",
            warning="#facc15",
            danger="#f87171",
            info="#38bdf8",
            shadow_color="rgba(0, 0, 0, 0.45)",
            is_dark=True,
        ),
        radii=RadiusTokens(sm=3, md=5, lg=6, xl=8),
        density="comfortable",
    ),
    "Arctic": DesignTokens(
        name="Arctic",
        description="Crisp frost-blue light workspace with glacial teal accents.",
        colors=ColorTokens(
            bg_window="#e9f1f5",
            bg_sidebar="#dfeaf0",
            bg_surface="#f7fbfd",
            bg_surface_alt="#eef6fa",
            bg_elevated="#ffffff",
            bg_input="#ffffff",
            bg_hover="#d8e7ef",
            bg_selected="#cbeaf2",
            bg_selected_inactive="#dce7ec",
            border_subtle="#c5d8e2",
            border_strong="#9eb9c8",
            border_focus="#0891b2",
            text_primary="#0f2430",
            text_secondary="#3c5a6b",
            text_muted="#6b8999",
            text_on_accent="#ffffff",
            accent="#0891b2",
            accent_hover="#0e7490",
            accent_subtle="#cffafe",
            success="#0d9488",
            warning="#d97706",
            danger="#e11d48",
            info="#0284c7",
            shadow_color="rgba(14, 54, 72, 0.12)",
            is_dark=False,
        ),
        radii=RadiusTokens(sm=5, md=7, lg=9, xl=12),
        density="comfortable",
    ),
    "Minimal": DesignTokens(
        name="Minimal",
        description="Ultra-clean low-chrome dark slate with sharp corners and quiet borders.",
        colors=ColorTokens(
            bg_window="#121212",
            bg_sidebar="#121212",
            bg_surface="#161616",
            bg_surface_alt="#1a1a1a",
            bg_elevated="#202020",
            bg_input="#181818",
            bg_hover="#242424",
            bg_selected="#263238",
            bg_selected_inactive="#212121",
            border_subtle="#222222",
            border_strong="#363636",
            border_focus="#e0e0e0",
            text_primary="#f0f0f0",
            text_secondary="#a8a8a8",
            text_muted="#949494",
            text_on_accent="#111111",
            accent="#d4d4d8",
            accent_hover="#ffffff",
            accent_subtle="#27272a",
            success="#4ade80",
            warning="#fbbf24",
            danger="#f87171",
            info="#93c5fd",
            shadow_color="rgba(0, 0, 0, 0.35)",
            is_dark=True,
        ),
        radii=RadiusTokens(sm=2, md=2, lg=3, xl=4),
        density="spacious",
    ),
    "Compact": DesignTokens(
        name="Compact",
        description="Dense power-user layout tailored for 1366x768 screens with emerald accents.",
        colors=ColorTokens(
            bg_window="#111618",
            bg_sidebar="#151b1e",
            bg_surface="#182024",
            bg_surface_alt="#1d262b",
            bg_elevated="#222d33",
            bg_input="#12181b",
            bg_hover="#253238",
            bg_selected="#144037",
            bg_selected_inactive="#1e292e",
            border_subtle="#253137",
            border_strong="#374850",
            border_focus="#10b981",
            text_primary="#e4ecee",
            text_secondary="#9fb2b8",
            text_muted="#889fa7",
            text_on_accent="#041912",
            accent="#10b981",
            accent_hover="#34d399",
            accent_subtle="#12382c",
            success="#10b981",
            warning="#f59e0b",
            danger="#ef4444",
            info="#38bdf8",
            shadow_color="rgba(0, 0, 0, 0.40)",
            is_dark=True,
        ),
        typography=TypographyTokens(size_xs=8, size_sm=8, size_base=9, size_md=10, size_lg=12, size_xl=14),
        spacing=SpacingTokens(xs=2, sm=4, md=6, lg=10, xl=14, row_height=24, compact_row_height=19, icon_sm=14, icon_md=18, icon_lg=44, grid_spacing=6),
        radii=RadiusTokens(sm=3, md=4, lg=5, xl=6),
        density="compact",
    ),
    "Classic": DesignTokens(
        name="Classic",
        description="Familiar crisp desktop GTK/XFCE-inspired neutral light theme.",
        colors=ColorTokens(
            bg_window="#e8e8e8",
            bg_sidebar="#dfdfdf",
            bg_surface="#ffffff",
            bg_surface_alt="#f5f5f5",
            bg_elevated="#f8f8f8",
            bg_input="#ffffff",
            bg_hover="#dcdcdc",
            bg_selected="#cde4fa",
            bg_selected_inactive="#e0e0e0",
            border_subtle="#c8c8c8",
            border_strong="#9e9e9e",
            border_focus="#2b6cb0",
            text_primary="#1e1e1e",
            text_secondary="#4a4a4a",
            text_muted="#767676",
            text_on_accent="#ffffff",
            accent="#2b6cb0",
            accent_hover="#2c5282",
            accent_subtle="#dbeafe",
            success="#2f855a",
            warning="#b7791f",
            danger="#c53030",
            info="#2b6cb0",
            shadow_color="rgba(0, 0, 0, 0.14)",
            is_dark=False,
        ),
        radii=RadiusTokens(sm=2, md=3, lg=4, xl=5),
        density="comfortable",
    ),
})

# A quiet player-style pair, after Juxtopposed's VLC redesign: one orange accent,
# neutral grays, near-black surfaces, and rectangles that are softened, not round.
# The Hearth pair: calm, spacious, light-first neutrals with hairline borders.
PRESET_THEMES["Hearth Light"] = DesignTokens(
    name="Hearth Light",
    description="Warm paper whites, hairline borders and quiet grays, made for the Hearth look.",
    colors=ColorTokens(
        bg_window="#fbfbfa",
        bg_sidebar="#f4f3f1",
        bg_surface="#ffffff",
        bg_surface_alt="#faf9f7",
        bg_elevated="#ffffff",
        bg_input="#ffffff",
        bg_hover="#f0efec",
        bg_selected="#e8e6e1",
        bg_selected_inactive="#f0efec",
        border_subtle="#e6e4df",
        border_strong="#d6d3cc",
        border_focus="#2f6fed",
        text_primary="#1d1d1f",
        text_secondary="#6b6b70",
        text_muted="#9a9aa0",
        text_on_accent="#ffffff",
        accent="#2f6fed",
        accent_hover="#1f5bd8",
        accent_subtle="#e7edfd",
        success="#1a7f37",
        warning="#9a6700",
        danger="#b42318",
        info="#2f6fed",
        shadow_color="rgba(0, 0, 0, 0.08)",
        is_dark=False,
    ),
    radii=RadiusTokens(sm=4, md=6, lg=10, xl=14),
    density="spacious",
)

PRESET_THEMES["Hearth Dark"] = DesignTokens(
    name="Hearth Dark",
    description="Near-black neutrals with hairline borders, the dark mirror of Hearth Light.",
    colors=ColorTokens(
        bg_window="#151514",
        bg_sidebar="#181817",
        bg_surface="#1c1c1b",
        bg_surface_alt="#202020",
        bg_elevated="#242423",
        bg_input="#1c1c1b",
        bg_hover="#242422",
        bg_selected="#2e2e2b",
        bg_selected_inactive="#232322",
        border_subtle="#2c2c2a",
        border_strong="#3a3a37",
        border_focus="#6f9bff",
        text_primary="#f2f1ee",
        text_secondary="#a8a7a2",
        text_muted="#7b7a76",
        text_on_accent="#0d0d0c",
        accent="#6f9bff",
        accent_hover="#8db0ff",
        accent_subtle="#1e2a44",
        success="#4ade80",
        warning="#fbbf24",
        danger="#f87171",
        info="#93c5fd",
        shadow_color="rgba(0, 0, 0, 0.5)",
        is_dark=True,
    ),
    radii=RadiusTokens(sm=4, md=6, lg=10, xl=14),
    density="spacious",
)

PRESET_THEMES["VLC Redesign Dark"] = DesignTokens(
    name="VLC Redesign Dark",
    description="Near-black surfaces, neutral grays and one traffic-cone orange accent.",
    colors=ColorTokens(
        bg_window="#0d0d0d",
        bg_sidebar="#111111",
        bg_surface="#161616",
        bg_surface_alt="#1b1b1b",
        bg_elevated="#212121",
        bg_input="#121212",
        bg_hover="#262626",
        bg_selected="#33220e",
        bg_selected_inactive="#222222",
        border_subtle="#2a2a2a",
        border_strong="#3d3d3d",
        border_focus="#ff8800",
        text_primary="#f2f2f2",
        text_secondary="#bdbdbd",
        text_muted="#8c8c8c",
        text_on_accent="#141414",
        accent="#ff8800",
        accent_hover="#ffa733",
        accent_subtle="#3a2410",
        success="#4ade80",
        warning="#fbbf24",
        danger="#f87171",
        info="#93c5fd",
        shadow_color="rgba(0, 0, 0, 0.55)",
        is_dark=True,
    ),
    radii=RadiusTokens(sm=3, md=5, lg=8, xl=12),
    density="comfortable",
)

PRESET_THEMES["VLC Redesign Light"] = DesignTokens(
    name="VLC Redesign Light",
    description="Paper whites and warm grays with the same traffic-cone orange accent.",
    colors=ColorTokens(
        bg_window="#f7f7f7",
        bg_sidebar="#efefef",
        bg_surface="#ffffff",
        bg_surface_alt="#fafafa",
        bg_elevated="#ffffff",
        bg_input="#ffffff",
        bg_hover="#ececec",
        bg_selected="#ffe6c7",
        bg_selected_inactive="#e8e8e8",
        border_subtle="#dedede",
        border_strong="#c2c2c2",
        border_focus="#e07800",
        text_primary="#171717",
        text_secondary="#4a4a4a",
        text_muted="#767676",
        text_on_accent="#ffffff",
        accent="#e07800",
        accent_hover="#c96900",
        accent_subtle="#ffe6c7",
        success="#15803d",
        warning="#b45309",
        danger="#b91c1c",
        info="#1d4ed8",
        shadow_color="rgba(0, 0, 0, 0.14)",
        is_dark=False,
    ),
    radii=RadiusTokens(sm=3, md=5, lg=8, xl=12),
    density="comfortable",
)



def build_stylesheet(tokens: DesignTokens) -> str:
    """Compile a full Qt Style Sheet from nice-l DesignTokens."""
    c = tokens.colors
    t = tokens.typography
    s = tokens.spacing
    r = tokens.radii
    dp = DENSITY_PROFILES.get(tokens.density, DENSITY_PROFILES["comfortable"])

    return f"""
QMainWindow, QDialog, QMessageBox, QInputDialog, QFileDialog, QWidget#NookRoot {{
    background-color: {c.bg_window};
    color: {c.text_primary};
    font-family: "{t.font_family}";
    font-size: {t.size_base}pt;
}}

QWidget {{
    color: {c.text_primary};
    font-family: "{t.font_family}";
    font-size: {t.size_base}pt;
    selection-background-color: {c.bg_selected};
    selection-color: {c.text_primary};
}}

QLabel {{
    background-color: transparent;
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QAbstractScrollArea::corner {{
    background-color: {c.bg_sidebar};
    border: none;
}}

QSplitter {{
    background-color: {c.bg_window};
}}

QMenuBar, QStatusBar {{
    background-color: {c.bg_sidebar};
    color: {c.text_primary};
    border-color: {c.border_subtle};
}}

QFrame#SidebarPanel {{
    background-color: {c.bg_sidebar};
    border-right: 1px solid {c.border_subtle};
}}

QFrame#InspectorPanel {{
    background-color: {c.bg_sidebar};
    border-left: 1px solid {c.border_subtle};
}}

QFrame#ToolbarFrame {{
    background-color: {c.bg_sidebar};
    border-bottom: 1px solid {c.border_subtle};
}}

QFrame#StatusBarFrame {{
    background-color: {c.bg_sidebar};
    border-top: 1px solid {c.border_subtle};
    min-height: 26px;
}}

QLabel#PageTitle {{
    font-size: {t.size_lg}pt;
    font-weight: 700;
    color: {c.text_primary};
}}

QListWidget#SettingsNav {{
    background-color: {c.bg_sidebar};
    border: 1px solid {c.border_subtle};
    border-radius: {r.md}px;
    padding: 6px;
    outline: none;
}}

QListWidget#SettingsNav::item {{
    padding: 7px 10px;
    border-radius: {r.sm}px;
    color: {c.text_secondary};
}}

QListWidget#SettingsNav::item:hover {{
    background-color: {c.bg_hover};
    color: {c.text_primary};
}}

QListWidget#SettingsNav::item:selected {{
    background-color: {c.accent_subtle};
    color: {c.accent};
}}

QTextBrowser#ChangesView {{
    background-color: {c.bg_surface};
    border: none;
    padding: 10px 12px;
    font-family: "{t.mono_family}";
    font-size: {t.size_base - 1}pt;
}}

QFrame#StatusBarFrame QLabel {{
    color: {c.text_secondary};
    font-size: {t.size_base - 1}pt;
    padding: 0px 2px;
}}

QFrame#Card, QFrame#MediaPlayerCard {{
    background-color: {c.bg_surface};
    border: 1px solid {c.border_subtle};
    border-radius: {r.lg}px;
}}

QLabel#MutedLabel {{
    color: {c.text_muted};
}}

QLabel#SecondaryLabel {{
    color: {c.text_secondary};
}}

QLabel#DangerLabel {{
    color: {c.danger};
}}

QLabel#SectionHeader {{
    color: {c.text_muted};
    font-size: {t.size_xs}pt;
    font-weight: 700;
    letter-spacing: 0.6px;
}}

QPushButton {{
    background-color: {c.bg_elevated};
    color: {c.text_primary};
    border: 1px solid {c.border_subtle};
    border-radius: {r.md}px;
    padding: {dp.padding_v}px {dp.padding_h}px;
}}

QPushButton:hover {{
    background-color: {c.bg_hover};
    border-color: {c.border_strong};
}}

QPushButton:pressed {{
    background-color: {c.bg_selected};
}}

QPushButton:disabled {{
    color: {c.text_muted};
    background-color: {c.bg_surface};
    border-color: {c.border_subtle};
}}

QPushButton#PrimaryButton {{
    background-color: {c.accent};
    color: {c.text_on_accent};
    border: 1px solid {c.accent};
    font-weight: 600;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {c.accent_hover};
    border-color: {c.accent_hover};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {c.text_primary};
    border: 1px solid transparent;
    border-radius: {r.md}px;
    padding: {dp.padding_v + 1}px {dp.padding_h}px;
}}

QPushButton#GhostButton:hover {{
    background-color: {c.bg_hover};
    border-color: {c.border_subtle};
}}

QPushButton#GhostButton:checked {{
    background-color: {c.accent_subtle};
    color: {c.accent};
    border-color: {c.border_focus};
}}

QToolButton {{
    background-color: transparent;
    color: {c.text_primary};
    border: 1px solid transparent;
    border-radius: {r.md}px;
    padding: 5px 7px;
    min-width: 22px;
}}

QToolButton:hover {{
    background-color: {c.bg_hover};
}}

QToolButton:checked {{
    background-color: {c.accent_subtle};
    color: {c.accent};
    border-color: {c.border_focus};
}}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit, QTextBrowser {{
    background-color: {c.bg_input};
    color: {c.text_primary};
    border: 1px solid {c.border_subtle};
    border-radius: {r.md}px;
    padding: {dp.padding_v}px {dp.padding_h - 2}px;
}}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus, QTextBrowser:focus {{
    border: 1px solid {c.border_focus};
}}

QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    background-color: {c.bg_elevated};
    border-left: 1px solid {c.border_subtle};
    width: 16px;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {c.bg_hover};
}}

QComboBox::drop-down {{
    border: none;
    width: 20px;
}}

QComboBox QAbstractItemView {{
    background-color: {c.bg_elevated};
    color: {c.text_primary};
    border: 1px solid {c.border_strong};
    selection-background-color: {c.bg_selected};
    selection-color: {c.text_primary};
}}

QAbstractItemView, QListView, QTreeView, QTableView, QListWidget, QTreeWidget, QTableWidget {{
    background-color: {c.bg_surface};
    alternate-background-color: {c.bg_surface_alt};
    color: {c.text_primary};
    gridline-color: {c.border_subtle};
    border: none;
    outline: 0;
    show-decoration-selected: 1;
}}

QTableView, QTableWidget {{
    border: 1px solid {c.border_subtle};
    border-radius: {r.md}px;
}}

QListView::item, QTreeView::item, QTableView::item, QListWidget::item, QTreeWidget::item, QTableWidget::item {{
    padding: 4px 8px;
    border-radius: {r.sm}px;
}}

QListView::item:hover, QTreeView::item:hover, QTableView::item:hover, QListWidget::item:hover, QTreeWidget::item:hover, QTableWidget::item:hover {{
    background-color: {c.bg_hover};
}}

QListView::item:selected, QTreeView::item:selected, QTableView::item:selected, QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{
    background-color: {c.bg_selected};
    color: {c.text_primary};
    border-radius: {r.sm}px;
}}

QHeaderView, QTableCornerButton::section {{
    background-color: {c.bg_sidebar};
    color: {c.text_secondary};
    border: none;
}}

QHeaderView::section {{
    background-color: {c.bg_sidebar};
    color: {c.text_muted};
    border: none;
    border-bottom: 1px solid {c.border_subtle};
    padding: 5px 10px;
    font-size: {t.size_base - 2}pt;
    font-weight: 600;
}}

QHeaderView::section:hover {{
    background-color: {c.bg_hover};
}}

QTabWidget::pane {{
    border: none;
    background-color: {c.bg_surface};
}}

QTabBar {{
    background-color: {c.bg_sidebar};
}}

QTabBar::tab {{
    background-color: {c.bg_sidebar};
    color: {c.text_secondary};
    border: 1px solid transparent;
    border-bottom: 2px solid transparent;
    padding: 5px 12px;
    margin-right: 2px;
    border-top-left-radius: {r.md}px;
    border-top-right-radius: {r.md}px;
}}

QTabBar::tab:hover {{
    background-color: {c.bg_hover};
    color: {c.text_primary};
}}

QTabBar::tab:selected {{
    background-color: {c.bg_surface};
    color: {c.text_primary};
    border-color: {c.border_subtle};
    border-bottom: 2px solid {c.accent};
}}

QFrame#TabHostFrame {{
    background-color: {c.bg_sidebar};
    border-bottom: 1px solid {c.border_subtle};
}}

QFrame#SingleTabHoverStrip {{
    background-color: {c.bg_sidebar};
}}

QFrame#SingleTabHoverStrip:hover {{
    background-color: {c.bg_hover};
}}

QFrame#SingleTabHoverPill {{
    background-color: {c.border_strong};
    border-radius: 2px;
}}

QFrame#ZenTopHoverTrigger {{
    background-color: {c.border_subtle};
}}

QFrame#ZenTopHoverTrigger:hover {{
    background-color: {c.accent};
}}

QFrame#VerticalTabsRail {{
    background-color: {c.bg_sidebar};
    border-bottom: 1px solid {c.border_subtle};
}}

QFrame#VerticalTabRow {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {r.md}px;
}}

QFrame#VerticalTabRow:hover {{
    background-color: {c.bg_hover};
}}

QFrame#VerticalTabRowActive {{
    background-color: {c.bg_selected};
    border: 1px solid {c.accent};
    border-radius: {r.md}px;
}}

QFrame#ZenCanvasFrame {{
    background-color: {c.bg_surface};
    border: 1px solid {c.border_subtle};
    border-radius: {r.xl}px;
}}

QFrame#SplitPaneActive {{
    background-color: {c.bg_surface};
    border: 2px solid {c.accent};
    border-radius: {r.md}px;
}}

QFrame#SplitPaneInactive {{
    background-color: {c.bg_surface};
    border: 1px solid {c.border_subtle};
    border-radius: {r.md}px;
}}

QFrame#SplitPaneHeader {{
    background-color: {c.bg_sidebar};
    border-bottom: 1px solid {c.border_subtle};
}}

QLabel#ActivePaneBadge {{
    background-color: {c.accent};
    color: {c.text_on_accent};
    border-radius: {r.sm}px;
    padding: 2px 6px;
    font-size: 7.5pt;
    font-weight: 700;
}}

QLabel#InactivePaneBadge {{
    background-color: {c.bg_elevated};
    color: {c.text_muted};
    border: 1px solid {c.border_subtle};
    border-radius: {r.sm}px;
    padding: 2px 6px;
    font-size: 7.5pt;
    font-weight: 600;
}}

QMenu {{
    background-color: {c.bg_elevated};
    color: {c.text_primary};
    border: 1px solid {c.border_strong};
    border-radius: {r.md}px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: {r.sm}px;
}}

QMenu::item:selected {{
    background-color: {c.bg_selected};
}}

QMenu::item:disabled {{
    color: {c.text_muted};
}}

QMenu::separator {{
    height: 1px;
    background-color: {c.border_subtle};
    margin: 4px 8px;
}}

QSplitter::handle {{
    background-color: {c.border_subtle};
    width: 1px;
    height: 1px;
}}

QSplitter::handle:hover {{
    background-color: {c.accent};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {c.border_strong};
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {c.text_muted};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background: {c.border_strong};
    min-width: 28px;
    border-radius: 4px;
}}

QProgressBar {{
    background-color: {c.bg_input};
    border: 1px solid {c.border_subtle};
    border-radius: {r.sm}px;
    text-align: center;
    height: 8px;
}}

QProgressBar::chunk {{
    background-color: {c.accent};
    border-radius: {r.sm}px;
}}

QSlider::groove:horizontal {{
    background: {c.bg_input};
    border: 1px solid {c.border_subtle};
    height: 6px;
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: {c.accent};
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: {c.text_primary};
    border: 2px solid {c.accent};
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 7px;
}}

QSlider::handle:horizontal:hover {{
    background: {c.accent_hover};
}}

QCheckBox, QRadioButton {{
    spacing: 6px;
    color: {c.text_primary};
}}

QCheckBox::indicator, QRadioButton::indicator {{
    width: 15px;
    height: 15px;
    background-color: {c.bg_input};
    border: 1px solid {c.border_strong};
}}

QCheckBox::indicator {{
    border-radius: 3px;
}}

QRadioButton::indicator {{
    border-radius: 8px;
}}

QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {c.accent};
}}

QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background-color: {c.accent};
    border-color: {c.accent};
}}

QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background-color: {c.bg_surface};
    border-color: {c.border_subtle};
}}

QGroupBox {{
    border: 1px solid {c.border_subtle};
    border-radius: {r.md}px;
    margin-top: 10px;
    padding-top: 10px;
    font-weight: 600;
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {c.text_secondary};
}}

QToolTip {{
    background-color: {c.bg_elevated};
    color: {c.text_primary};
    border: 1px solid {c.border_strong};
    border-radius: {r.sm}px;
    padding: 4px 8px;
}}
"""


def build_palette(tokens: DesignTokens):
    """Build a synchronized QPalette so Fusion style and native dialogs match nice-l dark/light themes."""
    from PySide6.QtGui import QColor, QPalette

    c = tokens.colors
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(c.bg_window))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(c.text_primary))
    pal.setColor(QPalette.ColorRole.Base, QColor(c.bg_surface))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(c.bg_surface_alt))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(c.bg_elevated))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(c.text_primary))
    pal.setColor(QPalette.ColorRole.Text, QColor(c.text_primary))
    pal.setColor(QPalette.ColorRole.Button, QColor(c.bg_elevated))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(c.text_primary))
    pal.setColor(QPalette.ColorRole.BrightText, QColor(c.accent))
    pal.setColor(QPalette.ColorRole.Link, QColor(c.accent))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(c.bg_selected))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(c.text_primary))
    pal.setColor(QPalette.ColorRole.Mid, QColor(c.border_subtle))
    pal.setColor(QPalette.ColorRole.Dark, QColor(c.bg_input))
    pal.setColor(QPalette.ColorRole.Light, QColor(c.border_strong))
    if hasattr(QPalette.ColorRole, "PlaceholderText"):
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(c.text_muted))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(c.text_muted))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(c.text_muted))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(c.text_muted))
    return pal


class ThemeManager:
    """Resolves active nice-l DesignTokens from presets, user overrides, and custom themes."""

    def __init__(self, config: ConfigManager, events: EventBus) -> None:
        self._config = config
        self._events = events
        self._last_applied_qss: str = ""
        self._last_applied_theme_sig: tuple[Any, ...] | None = None

    def list_theme_names(self) -> list[str]:
        custom = self._config.get("appearance.custom_themes", {}) or {}
        names = list(PRESET_THEMES.keys())
        for name in custom:
            if name not in names:
                names.append(name)
        return names

    def current_tokens(self) -> DesignTokens:
        theme_name = self._config.get("appearance.theme", "Hearth Dark")
        custom_themes = self._config.get("appearance.custom_themes", {}) or {}
        if theme_name in custom_themes:
            base = self._tokens_from_dict(theme_name, custom_themes[theme_name])
        else:
            base = PRESET_THEMES.get(theme_name, PRESET_THEMES["Hearth Dark"])

        c = base.colors
        accent = self._config.get("appearance.accent_color", "") or c.accent
        bg_window = self._config.get("appearance.bg_color", "") or c.bg_window
        text_primary = self._config.get("appearance.text_color", "") or c.text_primary
        bg_selected = self._config.get("appearance.selection_color", "") or c.bg_selected

        colors = ColorTokens(
            bg_window=bg_window,
            bg_sidebar=c.bg_sidebar if not self._config.get("appearance.bg_color", "") else _shift_hex(bg_window, 5 if c.is_dark else -6),
            bg_surface=c.bg_surface if not self._config.get("appearance.bg_color", "") else _shift_hex(bg_window, 9 if c.is_dark else 8),
            bg_surface_alt=c.bg_surface_alt,
            bg_elevated=c.bg_elevated,
            bg_input=c.bg_input,
            bg_hover=c.bg_hover,
            bg_selected=bg_selected,
            bg_selected_inactive=c.bg_selected_inactive,
            border_subtle=c.border_subtle,
            border_strong=c.border_strong,
            border_focus=accent,
            text_primary=text_primary,
            text_secondary=c.text_secondary,
            text_muted=c.text_muted,
            text_on_accent=c.text_on_accent,
            accent=accent,
            accent_hover=_shift_hex(accent, 18 if c.is_dark else -18),
            accent_subtle=c.accent_subtle if accent == c.accent else _rgba(accent, 0.22),
            success=c.success,
            warning=c.warning,
            danger=c.danger,
            info=c.info,
            shadow_color=c.shadow_color,
            is_dark=c.is_dark,
        )

        font_family = self._config.get("appearance.font_family", base.typography.font_family)
        font_size = int(self._config.get("appearance.font_size", base.typography.size_base))
        typography = TypographyTokens(
            font_family=font_family,
            mono_family=base.typography.mono_family,
            size_xs=max(7, font_size - 2),
            size_sm=max(8, font_size - 1),
            size_base=font_size,
            size_md=font_size + 1,
            size_lg=font_size + 3,
            size_xl=font_size + 6,
        )

        density = self._config.get("appearance.density", base.density)
        dp = DENSITY_PROFILES.get(density, DENSITY_PROFILES["comfortable"])
        row_height = int(self._config.get("appearance.row_height", dp.row_height))
        grid_spacing = int(self._config.get("appearance.grid_spacing", dp.grid_spacing))
        icon_size = int(self._config.get("appearance.icon_size", base.spacing.icon_lg))
        spacing = SpacingTokens(
            xs=base.spacing.xs,
            sm=base.spacing.sm,
            md=base.spacing.md,
            lg=base.spacing.lg,
            xl=base.spacing.xl,
            row_height=row_height,
            compact_row_height=dp.compact_row_height,
            icon_sm=base.spacing.icon_sm,
            icon_md=base.spacing.icon_md,
            icon_lg=icon_size,
            grid_spacing=grid_spacing,
        )

        reduced_motion = bool(self._config.get("appearance.reduced_motion", False))
        intensity = self._config.get("appearance.animation_intensity", "subtle")
        speed = max(0.25, float(self._config.get("appearance.animation_speed", 1.0)))
        if reduced_motion or intensity == "off":
            animations = AnimationTokens(fast_ms=0, normal_ms=0, slow_ms=0, reduced_motion=True)
        else:
            factor = (0.75 if intensity == "subtle" else 1.15) / speed
            animations = AnimationTokens(
                fast_ms=max(20, int(90 * factor)),
                normal_ms=max(40, int(160 * factor)),
                slow_ms=max(60, int(240 * factor)),
                reduced_motion=False,
            )

        return DesignTokens(
            name=base.name,
            description=base.description,
            colors=colors,
            typography=typography,
            spacing=spacing,
            radii=base.radii,
            animations=animations,
            density=density,
        )

    def current_stylesheet(self) -> str:
        return build_stylesheet(self.current_tokens())

    def apply_to_app(self, qapp: Any) -> None:
        """Apply Fusion style, synchronized QPalette, and nice-l QSS to QApplication when changed."""
        if qapp is None:
            return
        tokens = self.current_tokens()
        sig = (
            tokens.name,
            tokens.colors.__dict__,
            tokens.typography.__dict__,
            tokens.spacing.__dict__,
            tokens.radii.__dict__,
            tokens.density,
        )
        qss = build_stylesheet(tokens)
        try:
            from nookfm.design.elements import element_qss

            qss += element_qss(self._config, tokens)
        except Exception:
            logger.debug("Element style skipped", exc_info=True)
        if sig == self._last_applied_theme_sig and qss == self._last_applied_qss:
            return
        try:
            # Once a stylesheet is set, style() is a wrapper whose name is empty, so a name
            # check re-set Fusion on every change (about 0.6 s of global repolish). Remember instead.
            if not getattr(self, "_fusion_applied", False):
                cur_style = qapp.style().objectName().lower() if qapp.style() is not None else ""
                if cur_style != "fusion":
                    qapp.setStyle("Fusion")
                self._fusion_applied = True
            new_palette = build_palette(tokens)
            # Setting a palette repolishes every widget; skip it when only the sheet changed.
            if qapp.palette() != new_palette:
                qapp.setPalette(new_palette)
        except Exception:
            logger.debug("Unable to apply Fusion palette cleanly", exc_info=True)
        qapp.setStyleSheet(qss)
        self._last_applied_qss = qss
        self._last_applied_theme_sig = sig

    def save_custom_theme(self, name: str, tokens: DesignTokens | None = None) -> None:
        tok = tokens or self.current_tokens()
        data = tok.to_dict()
        data["name"] = name
        custom = dict(self._config.get("appearance.custom_themes", {}) or {})
        custom[name] = data
        self._config.set("appearance.custom_themes", custom)
        self._config.set("appearance.theme", name)
        self._events.emit("theme.changed", name)

    def export_theme(self, target: Path, name: str | None = None) -> None:
        if name and name in PRESET_THEMES:
            tok = PRESET_THEMES[name]
        else:
            tok = self.current_tokens()
        target.write_text(json.dumps(tok.to_dict(), indent=2) + "\n", encoding="utf-8")

    def import_theme(self, source: Path) -> str:
        raw = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or "colors" not in raw:
            raise ValueError("Invalid NookFM theme file")
        name = str(raw.get("name") or source.stem).strip() or "Imported Theme"
        custom = dict(self._config.get("appearance.custom_themes", {}) or {})
        custom[name] = raw
        self._config.set("appearance.custom_themes", custom)
        self._config.set("appearance.theme", name)
        self._events.emit("theme.changed", name)
        return name

    @staticmethod
    def _tokens_from_dict(name: str, data: dict[str, Any]) -> DesignTokens:
        fallback = PRESET_THEMES["Hearth Dark"]
        c_raw = {**fallback.colors.__dict__, **(data.get("colors") or {})}
        t_raw = {**fallback.typography.__dict__, **(data.get("typography") or {})}
        s_raw = {**fallback.spacing.__dict__, **(data.get("spacing") or {})}
        r_raw = {**fallback.radii.__dict__, **(data.get("radii") or {})}
        return DesignTokens(
            name=name,
            description=str(data.get("description", "Custom user theme")),
            colors=ColorTokens(**c_raw),
            typography=TypographyTokens(**t_raw),
            spacing=SpacingTokens(**s_raw),
            radii=RadiusTokens(**r_raw),
            density=str(data.get("density", "comfortable")),
        )
