"""Zen-inspired layout presets, topbar element registry, and interaction logic helpers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LayoutSpec:
    layout_id: str
    name: str
    tagline: str
    description: str
    uses_vertical_tabs: bool = False
    auto_hide_chrome: bool = False
    compact_toolbar: bool = False
    framed_canvas: bool = False


WINDOW_LAYOUTS: tuple[LayoutSpec, ...] = (
    LayoutSpec(
        layout_id="classic",
        name="Classic (Default)",
        tagline="Top Toolbar + Horizontal Tabs",
        description="Original NookFM workspace: full top navigation toolbar, horizontal collapsible tab bar, and 3-pane explorer.",
        uses_vertical_tabs=False,
        auto_hide_chrome=False,
        compact_toolbar=False,
        framed_canvas=False,
    ),
    LayoutSpec(
        layout_id="zen_sidebar",
        name="Zen Vertical Tabs",
        tagline="Vertical Tab Rail + Top Bar",
        description="Inspired by Zen Browser Multiple Toolbars: moves tabs into a vertical sidebar rail above Places while keeping the top address bar clean.",
        uses_vertical_tabs=True,
        auto_hide_chrome=False,
        compact_toolbar=False,
        framed_canvas=False,
    ),
    LayoutSpec(
        layout_id="zen_single",
        name="Zen Single Toolbar",
        tagline="Unified Slim Chrome + Vertical Tabs",
        description="Inspired by Zen Browser Single Toolbar: eliminates the horizontal tab strip and compresses the top bar for maximum file height on 1366x768.",
        uses_vertical_tabs=True,
        auto_hide_chrome=False,
        compact_toolbar=True,
        framed_canvas=False,
    ),
    LayoutSpec(
        layout_id="zen_compact",
        name="Zen Compact Mode",
        tagline="Auto-Hiding Top Chrome (Hover Reveal)",
        description="Inspired by Zen Browser Compact Mode: hides top toolbar chrome until you hover the top edge or press Ctrl+L/F/T, using vertical tabs.",
        uses_vertical_tabs=True,
        auto_hide_chrome=True,
        compact_toolbar=True,
        framed_canvas=False,
    ),
    LayoutSpec(
        layout_id="zen_clean",
        name="Zen Floating Canvas",
        tagline="Framed Rounded Panes + Airy Padding",
        description="Inspired by Zen Browser's calm workspace: frames the file canvas with subtle gutters, rounded surface cards, and quiet chrome.",
        uses_vertical_tabs=False,
        auto_hide_chrome=False,
        compact_toolbar=True,
        framed_canvas=True,
    ),
)

_LAYOUT_BY_ID: dict[str, LayoutSpec] = {spec.layout_id: spec for spec in WINDOW_LAYOUTS}


def resolve_layout(layout_id: str | None) -> LayoutSpec:
    """Return matching LayoutSpec, defaulting safely to classic."""
    if not layout_id:
        return _LAYOUT_BY_ID["classic"]
    return _LAYOUT_BY_ID.get(str(layout_id).strip(), _LAYOUT_BY_ID["classic"])


TOPBAR_ELEMENT_LABELS: tuple[tuple[str, str], ...] = (
    ("nav_buttons", "Back / Forward / Up / Home / Refresh"),
    ("location_bar", "Address Bar & Clickable Breadcrumbs"),
    ("view_switcher", "View Mode Buttons (Grid, List, Compact, Gallery, Column, Tree)"),
    ("split_view", "Split View Toggle Button (◫)"),
    ("hidden_toggle", "Show Hidden Files Toggle (.*)"),
    ("zoxide", "Zoxide Quick Jump Button (z)"),
    ("search", "s-search Drawer Button"),
    ("convert", "ffc Conversion Center Button"),
    ("batch", "Batch Actions Button"),
    ("hotkeys", "Keyboard Shortcuts Overlay Button"),
    ("inspector", "Right Inspector Toggle Button"),
    ("settings", "Settings Center Gear Button"),
    ("layout_editor", "Layout Editor Toggle"),
)

DEFAULT_TOPBAR_ELEMENTS: dict[str, bool] = {key: True for key, _label in TOPBAR_ELEMENT_LABELS}

VALID_SPLIT_ORIENTATIONS: tuple[str, str] = ("horizontal", "vertical")
MIN_SPRING_HOVER_DELAY_MS = 250
MAX_SPRING_HOVER_DELAY_MS = 2000
DEFAULT_SPRING_HOVER_DELAY_MS = 650


def normalize_split_orientation(orientation: str | None) -> str:
    """Return a valid split orientation ('horizontal' or 'vertical')."""
    raw = (orientation or "").strip().lower()
    if raw in VALID_SPLIT_ORIENTATIONS:
        return raw
    return "horizontal"


def clamp_spring_hover_delay(delay_ms: int | float | None) -> int:
    """Clamp spring-loaded drag-hover dwell delay to a responsive, safe range."""
    try:
        val = int(delay_ms if delay_ms is not None else DEFAULT_SPRING_HOVER_DELAY_MS)
    except (TypeError, ValueError):
        val = DEFAULT_SPRING_HOVER_DELAY_MS
    return max(MIN_SPRING_HOVER_DELAY_MS, min(MAX_SPRING_HOVER_DELAY_MS, val))


def should_hover_select(click_mode: str, hover_mode: str, legacy_single_click_select: bool = True) -> bool:
    """Determine whether hovering over an item selects it automatically."""
    raw = (hover_mode or "").strip().lower()
    if raw == "off":
        return False
    if raw == "always":
        return True
    if (click_mode or "double").strip().lower() == "single":
        return True if raw == "single_click_only" else bool(legacy_single_click_select)
    return False


def should_collapse_tab_bar(tab_count: int, auto_collapse_single_tab: bool) -> bool:
    """Return True when only <= 1 tab remains and single-tab collapse is enabled."""
    return bool(auto_collapse_single_tab) and tab_count <= 1


def should_close_window_on_last_tab(tab_count: int, is_pinned: bool) -> bool:
    """Return True when closing the sole remaining unpinned tab should close the window/app."""
    return tab_count <= 1 and not is_pinned
