"""Complete design presets: one choice that sets a whole arrangement and look.

A preset is only a bundle of normal setting values (theme, density, icon sizes, default
view, toolbar elements, sidebar arrangement, per-part looks, Settings window style).
Applying one writes those keys, so everything stays editable in Settings and in the
layout editor, and the previous values are remembered so "Restore previous" undoes it.

The looks are original: they borrow general layout ideas (source-list sidebar, wide
toolbar, details-first list) from public descriptions of each style, with no
trademarks, logos or proprietary assets.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

DEFAULT_PRESET = "atlas"
PRESET_KEY = "appearance.design_preset"
VARIANT_KEY_NAME = "appearance.design_variant"
BACKUP_KEY = "appearance.design_preset_backup"
SETTINGS_VARIANT_KEY = "appearance.settings_variant"
ENABLED_KEY = "design.presets"  # master switch: off keeps the plain Hearth Settings window

_ALL_ELEMENTS = (
    "nav_buttons", "location_bar", "view_switcher", "split_view", "hidden_toggle", "zoxide",
    "search", "convert", "batch", "hotkeys", "inspector", "settings", "layout_editor",
)


def _elements(*on: str) -> dict[str, bool]:
    # The Layout Editor button always stays: a preset must never hide the way back to the editor.
    return {key: (key in on or key == "layout_editor") for key in _ALL_ELEMENTS}


def _parts(style: str) -> dict[str, str]:
    from nookfm.design.parts import PART_IDS

    return {part: style for part in PART_IDS}


@dataclass(frozen=True)
class SettingsVariant:
    """How the Settings window itself looks for a preset."""

    variant_id: str
    nav_position: str = "left"  # "left" list or "top" tab strip
    nav_width: int = 210
    row_pad: int = 7
    radius: int = 8
    selection: str = "pill"  # "pill", "bar", "flat", "block"
    spacing: int = 8
    title_pt: int = 0  # 0 = keep default


@dataclass(frozen=True)
class DesignPreset:
    preset_id: str
    label: str
    tagline: str
    description: str
    values: dict[str, Any] = field(default_factory=dict)
    settings: SettingsVariant = SettingsVariant("atlas")


def _build() -> list[DesignPreset]:
    atlas_parts = _parts("atlas")
    classic_parts = _parts("classic")
    return [
        DesignPreset(
            "atlas", "Hearth (default)", "Calm, dark, spacious",
            "The shipping look: near-black neutrals, hairline borders, one blue accent.",
            {
                "appearance.theme": "Hearth Dark", "appearance.accent_color": "", "appearance.selection_color": "",
                "appearance.layout": "classic", "appearance.density": "comfortable",
                "appearance.icon_size": 56, "appearance.grid_spacing": 10, "appearance.row_height": 32,
                "appearance.show_breadcrumbs": True, "appearance.topbar_elements": _elements(*_ALL_ELEMENTS),
                "appearance.part_styles": atlas_parts, "files.default_view": "detailed", "files.list_icon_size": 32,
                "sidebars.density": "comfortable", "sidebars.left_width": 190, "sidebars.left_side": "left",
                "sidebars.right_visible": True,
            },
            SettingsVariant("atlas"),
        ),
        DesignPreset(
            "jux", "Ember", "Hierarchy first, chrome out of the way",
            "Neutral canvas with one vivid accent, big type scale steps, generous spacing, "
            "one path per job: a short toolbar, a quiet sidebar, thick controls and hover chrome.",
            {
                "appearance.theme": "Hearth Dark", "appearance.accent_color": "#ff8a3d", "appearance.selection_color": "",
                "appearance.layout": "zen_clean", "appearance.density": "spacious",
                "appearance.icon_size": 72, "appearance.grid_spacing": 16, "appearance.row_height": 38,
                "appearance.show_breadcrumbs": True,
                "appearance.topbar_elements": _elements("nav_buttons", "location_bar", "view_switcher", "search", "inspector", "settings"),
                "appearance.part_styles": atlas_parts, "files.default_view": "grid", "files.list_icon_size": 40,
                "sidebars.density": "spacious", "sidebars.left_width": 200, "sidebars.left_side": "left",
                "sidebars.right_visible": False, "design.thick_seek": True, "design.hover_chrome": True,
                "design.home_page": True, "design.toast_shows_shortcut": True,
            },
            SettingsVariant("jux", "left", 200, 10, 12, "pill", 14, 22),
        ),
        DesignPreset(
            "finder", "Alcove (source list)", "Light source list, icon grid",
            "A bright source-list sidebar, a slim toolbar with view switcher and search, "
            "rounded selections and an icon grid by default.",
            {
                "appearance.theme": "Hearth Light", "appearance.accent_color": "#0a84ff", "appearance.selection_color": "",
                "appearance.layout": "classic", "appearance.density": "comfortable",
                "appearance.icon_size": 64, "appearance.grid_spacing": 12, "appearance.row_height": 28,
                "appearance.show_breadcrumbs": True,
                "appearance.topbar_elements": _elements("nav_buttons", "location_bar", "view_switcher", "search", "inspector", "settings"),
                "appearance.part_styles": atlas_parts, "files.default_view": "grid", "files.list_icon_size": 24,
                "sidebars.density": "comfortable", "sidebars.left_width": 180, "sidebars.left_side": "left",
                "sidebars.right_visible": False,
            },
            SettingsVariant("finder", "left", 190, 6, 7, "pill", 8),
        ),
        DesignPreset(
            "thunar", "Compact GTK (Thunar-style)", "Plain, fast, details list",
            "A dense details list, a narrow places sidebar, a full toolbar with the address bar, "
            "square selections and a classic light theme.",
            {
                "appearance.theme": "Classic", "appearance.accent_color": "", "appearance.selection_color": "",
                "appearance.layout": "classic", "appearance.density": "compact",
                "appearance.icon_size": 48, "appearance.grid_spacing": 6, "appearance.row_height": 24,
                "appearance.show_breadcrumbs": True,
                "appearance.topbar_elements": _elements("nav_buttons", "location_bar", "view_switcher", "hidden_toggle", "search", "settings"),
                "appearance.part_styles": classic_parts, "files.default_view": "detailed", "files.list_icon_size": 24,
                "sidebars.density": "compact", "sidebars.left_width": 170, "sidebars.left_side": "left",
                "sidebars.right_visible": False,
            },
            SettingsVariant("thunar", "left", 180, 4, 2, "flat", 6),
        ),
        DesignPreset(
            "dolphin", "Panels (Dolphin-style)", "Places panel, split view, info panel",
            "Power-user layout: places panel, details view with an info panel on the right, "
            "split and filter within reach, blue accent.",
            {
                "appearance.theme": "Nook Light", "appearance.accent_color": "#3daee9", "appearance.selection_color": "",
                "appearance.layout": "classic", "appearance.density": "comfortable",
                "appearance.icon_size": 56, "appearance.grid_spacing": 8, "appearance.row_height": 28,
                "appearance.show_breadcrumbs": True,
                "appearance.topbar_elements": _elements("nav_buttons", "location_bar", "view_switcher", "split_view", "hidden_toggle", "search", "inspector", "settings"),
                "appearance.part_styles": classic_parts, "files.default_view": "detailed", "files.list_icon_size": 28,
                "sidebars.density": "comfortable", "sidebars.left_width": 200, "sidebars.left_side": "left",
                "sidebars.right_visible": True,
            },
            SettingsVariant("dolphin", "left", 220, 6, 4, "bar", 8),
        ),
        DesignPreset(
            "explorer", "Navigation Pane (Explorer-style)", "Navigation pane, details, command bar",
            "Navigation pane on the left, a details list with a preview pane, a command-style toolbar, "
            "light surfaces and a single blue accent.",
            {
                "appearance.theme": "Arctic", "appearance.accent_color": "#0067c0", "appearance.selection_color": "",
                "appearance.layout": "classic", "appearance.density": "comfortable",
                "appearance.icon_size": 48, "appearance.grid_spacing": 8, "appearance.row_height": 30,
                "appearance.show_breadcrumbs": True,
                "appearance.topbar_elements": _elements("nav_buttons", "location_bar", "view_switcher", "search", "batch", "inspector", "settings"),
                "appearance.part_styles": atlas_parts, "files.default_view": "detailed", "files.list_icon_size": 24,
                "sidebars.density": "comfortable", "sidebars.left_width": 200, "sidebars.left_side": "left",
                "sidebars.right_visible": True,
            },
            SettingsVariant("explorer", "top", 210, 6, 4, "bar", 8),
        ),
        DesignPreset(
            "mix", "Mix (Ember + Alcove)", "Ember hierarchy, bright source list",
            "The calm hierarchy and hover chrome of Ember with the bright source list and "
            "rounded selections of the Alcove preset.",
            {
                "appearance.theme": "Hearth Light", "appearance.accent_color": "#ff8a3d", "appearance.selection_color": "",
                "appearance.layout": "zen_clean", "appearance.density": "spacious",
                "appearance.icon_size": 68, "appearance.grid_spacing": 14, "appearance.row_height": 36,
                "appearance.show_breadcrumbs": True,
                "appearance.topbar_elements": _elements("nav_buttons", "location_bar", "view_switcher", "search", "inspector", "settings"),
                "appearance.part_styles": atlas_parts, "files.default_view": "grid", "files.list_icon_size": 32,
                "sidebars.density": "comfortable", "sidebars.left_width": 190, "sidebars.left_side": "left",
                "sidebars.right_visible": False, "design.thick_seek": True, "design.hover_chrome": True,
                "design.home_page": True, "design.toast_shows_shortcut": True,
            },
            SettingsVariant("mix", "left", 200, 9, 10, "pill", 12, 20),
        ),
    ]


PRESETS: list[DesignPreset] = _build()

# Each design picks a default element style; Settings > Appearance > Element style overrides it.
_PRESET_ELEMENT_STYLE = {"atlas": "default", "jux": "soft", "finder": "soft", "thunar": "default",
                         "dolphin": "flat", "explorer": "square", "mix": "glass"}
for _p in PRESETS:
    _p.values["appearance.element_style"] = _PRESET_ELEMENT_STYLE.get(_p.preset_id, "default")
    _p.values["appearance.address_bar_position"] = "top"
    _p.values["sidebars.icons_only"] = False


# Right panel defaults per design (inspector.* keys; also editable in Settings > Sidebars).
# None for actions means the full default set. Order [] means the built-in order.
def _core(*ids: str) -> list[dict[str, Any]]:
    from nookfm.ui.inspector_layout import LABELS

    return [{"id": f"core_{i}", "kind": "core", "action": i, "label": LABELS[i]} for i in ids]


_PRESET_INSPECTOR: dict[str, dict[str, Any]] = {
    "jux": {"inspector.actions": _core("open", "copy", "delete"), "inspector.preview_height": 300,
            "inspector.action_columns": 3, "inspector.show_add_button": False},
    "dolphin": {"inspector.section_order": ["title", "preview", "details", "actions", "extra"],
                "inspector.preview_height": 180, "inspector.action_columns": 4},
    "explorer": {"inspector.section_order": ["actions", "preview", "title", "details", "extra"],
                 "inspector.preview_height": 200, "inspector.action_columns": 4},
}
for _p in PRESETS:
    _d = {"inspector.section_order": [], "inspector.hidden_sections": [], "inspector.preview_height": 240,
          "inspector.action_columns": 3, "inspector.actions": None, "inspector.show_add_button": True}
    _d.update(_PRESET_INSPECTOR.get(_p.preset_id, {}))
    _p.values.update(_d)


def _compact_rail() -> DesignPreset:
    """Hearth look with the address bar at the bottom and a narrow icons-only left sidebar."""
    atlas = PRESETS[0]
    values = dict(atlas.values)
    values.update({"appearance.address_bar_position": "bottom", "sidebars.icons_only": True,
                   "sidebars.left_width": 40, "appearance.density": "compact", "sidebars.density": "compact"})
    return DesignPreset(
        "compact_rail", "Compact Rail", "Icons on the left, address bar at the bottom",
        "Hearth look with a 40 px icons-only sidebar (names in tooltips, thin dividers, the current place lit) "
        "and the address bar at the bottom. Both are plain options and work in any design.",
        values, SettingsVariant("atlas"),
    )


PRESETS.append(_compact_rail())


def preset_ids() -> list[str]:
    return [p.preset_id for p in PRESETS]


def get_preset(preset_id: str | None) -> DesignPreset | None:
    for preset in PRESETS:
        if preset.preset_id == preset_id:
            return preset
    return None


def preset_choices() -> list[tuple[str, str]]:
    return [(p.preset_id, p.label) for p in PRESETS]


def current_preset(config: Any) -> str:
    value = str(config.get(PRESET_KEY, DEFAULT_PRESET) or DEFAULT_PRESET)
    return value if value in preset_ids() else DEFAULT_PRESET


def _batch(config: Any):
    """config.batch() when the config has it (a staged or plain object still works)."""
    from contextlib import nullcontext

    fn = getattr(config, "batch", None)
    return fn() if callable(fn) else nullcontext()


def _copy(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def apply_preset(config: Any, preset_id: str) -> int:
    """Write a preset's keys. The values it replaces are saved so it can be undone.

    Returns how many keys were written; an unknown id writes nothing.
    """
    preset = get_preset(preset_id)
    if preset is None:
        return 0
    backup = config.get(BACKUP_KEY, None)
    # Keep the oldest backup while presets are chained, so Restore returns to the user's own setup.
    if not isinstance(backup, dict) or not backup.get("values"):
        backup = {"preset": current_preset(config), "values": {key: _copy(config.get(key, None)) for key in preset.values}}
    else:
        values = dict(backup["values"])
        for key in preset.values:
            values.setdefault(key, _copy(config.get(key, None)))
        backup = {"preset": backup.get("preset", DEFAULT_PRESET), "values": values}
    from nookfm.design.parts import overall_style

    with _batch(config):
        config.set(BACKUP_KEY, backup, save=False)
        for key, value in preset.values.items():
            config.set(key, _copy(value), save=False)
        config.set("appearance.topbar_order", [], save=False)
        config.set(SETTINGS_VARIANT_KEY, preset.settings.variant_id, save=False)
        config.set(PRESET_KEY, preset.preset_id, save=False)
        config.set("appearance.design_variant", "default", save=False)
        config.set("appearance.ui_style", overall_style(config), save=False)
        config.set("appearance.ui_style", overall_style(config), save=True)
    return len(preset.values)


def has_backup(config: Any) -> bool:
    backup = config.get(BACKUP_KEY, None)
    return isinstance(backup, dict) and bool(backup.get("values"))


def restore_previous(config: Any) -> int:
    """Put back the values the first applied preset replaced."""
    backup = config.get(BACKUP_KEY, None)
    if not isinstance(backup, dict) or not backup.get("values"):
        return 0
    count = 0
    with _batch(config):
        for key, value in backup["values"].items():
            if value is None:
                continue
            config.set(key, _copy(value), save=False)
            count += 1
        config.set(PRESET_KEY, str(backup.get("preset", DEFAULT_PRESET)), save=False)
        config.set(VARIANT_KEY_NAME, "default", save=False)
        config.set(SETTINGS_VARIANT_KEY, "atlas", save=False)
        config.set(BACKUP_KEY, {}, save=True)
    return count


def settings_variant(config: Any) -> SettingsVariant:
    """The Settings window style for the active preset (Hearth when presets are off)."""
    if not bool(config.get(ENABLED_KEY, True)):
        return SettingsVariant("atlas")
    wanted = str(config.get(SETTINGS_VARIANT_KEY, "atlas") or "atlas")
    for preset in PRESETS:
        if preset.settings.variant_id == wanted:
            return preset.settings
    return SettingsVariant("atlas")


def settings_variant_qss(config: Any, variant: SettingsVariant) -> str:
    """Extra stylesheet that gives the Settings window the preset's navigation look."""
    from nookfm.design.parts import ATLAS_COLORS_DARK, theme_is_dark

    dark = theme_is_dark(config)
    accent = str(config.get("appearance.accent_color", "") or "") or "#6f9bff"
    if dark:
        c = dict(ATLAS_COLORS_DARK)
    else:
        c = {"window": "#f6f5f2", "surface": "#ffffff", "sidebar": "#efeeea", "hairline": "#dcdad4", "text": "#1f1e1c",
             "secondary": "#5c5b56", "muted": "#8a8984", "hover": "#e8e6e0", "selected": "#e2e0da"}
    top = variant.nav_position == "top"
    if variant.selection == "pill":
        sel = f"background: {accent}; color: #ffffff; border-radius: {variant.radius}px; font-weight: 600;"
    elif variant.selection == "bar":
        edge = "border-bottom" if top else "border-left"
        sel = f"background: {c['selected']}; color: {c['text']}; border-radius: {variant.radius}px; {edge}: 3px solid {accent};"
    elif variant.selection == "flat":
        sel = f"background: {accent}; color: #ffffff; border-radius: {variant.radius}px;"
    else:
        sel = f"background: {c['selected']}; color: {c['text']};"
    pad = variant.row_pad
    nav_item = f"padding: {pad}px {pad + 4}px; border-radius: {variant.radius}px; color: {c['secondary']};"
    if top:
        nav_item += " margin-right: 2px;"
    title = f"QLabel#PageTitle {{ font-size: {variant.title_pt}pt; }}" if variant.title_pt else ""
    return f"""
    QListWidget#SettingsNav {{ background: {c['sidebar']}; border: 1px solid {c['hairline']}; border-radius: {variant.radius + 2}px; padding: {max(3, pad // 2)}px; outline: 0; }}
    QListWidget#SettingsNav::item {{ {nav_item} }}
    QListWidget#SettingsNav::item:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QListWidget#SettingsNav::item:selected {{ {sel} }}
    {title}
    """


def apply_settings_variant(config: Any, window: Any) -> None:
    """Restyle a Settings window for the active preset: nav position, width, rows, spacing."""
    variant = settings_variant(config)
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QBoxLayout, QListView
    except Exception:
        return
    nav = getattr(window, "_nav", None)
    body = getattr(window, "_body_layout", None)
    if nav is None:
        return
    top = variant.nav_position == "top"
    if body is not None:
        body.setDirection(QBoxLayout.TopToBottom if top else QBoxLayout.LeftToRight)
        body.setSpacing(variant.spacing)
    if top:
        nav.setFlow(QListView.LeftToRight)
        nav.setWrapping(True)
        nav.setMinimumWidth(0)
        nav.setMaximumWidth(16777215)
        nav.setFixedHeight(112)
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    else:
        nav.setFlow(QListView.TopToBottom)
        nav.setWrapping(False)
        nav.setMinimumHeight(0)
        nav.setMaximumHeight(16777215)
        nav.setFixedWidth(variant.nav_width)
    root = window.layout()
    if root is not None:
        root.setSpacing(variant.spacing)
    window.setProperty("_nookfm_settings_variant", variant.variant_id)
    try:
        base = window.styleSheet()
        marker = "/*variant*/"
        if marker in base:
            base = base.split(marker)[0]
        window.setStyleSheet(base + marker + settings_variant_qss(config, variant))
    except Exception:
        pass


def sidebar_overlay_qss(config: Any) -> str:
    """Extra sidebar rules for the active preset (empty for Hearth Dark or when presets are off)."""
    if not bool(config.get(ENABLED_KEY, True)):
        return ""
    vid = settings_variant(config).variant_id
    if vid == "atlas":
        return ""
    from nookfm.design.parts import theme_is_dark

    dark = theme_is_dark(config)
    accent = str(config.get("appearance.accent_color", "") or "") or "#6f9bff"
    sel_text = "#ffffff"
    hover = "rgba(255,255,255,0.06)" if dark else "rgba(0,0,0,0.05)"
    idle = "rgba(255,255,255,0.10)" if dark else "rgba(0,0,0,0.08)"
    sel = {"pill": f"background: {accent}; color: {sel_text}; font-weight: 600;"}
    rules = {
        # radius, selected rule, row min height
        "jux": (12, sel["pill"], 30),
        "mix": (10, sel["pill"], 28),
        "finder": (7, f"background: {idle}; font-weight: 600;", 24),
        "thunar": (0, f"background: {accent}; color: {sel_text};", 20),
        "dolphin": (4, f"background: {idle}; border-left: 3px solid {accent};", 24),
        "explorer": (3, f"background: {idle}; border-left: 3px solid {accent};", 26),
    }
    if vid not in rules:
        return ""
    radius, selected, row = rules[vid]
    both = "QFrame#Sidebar, QFrame#SidebarPanel"
    return f"""
    QFrame#Sidebar QPushButton, QFrame#Sidebar QToolButton, QFrame#SidebarPanel QPushButton, QFrame#SidebarPanel QToolButton {{
        border-radius: {radius}px; min-height: {row}px; text-align: left;
    }}
    QFrame#Sidebar QPushButton:hover, QFrame#Sidebar QToolButton:hover, QFrame#SidebarPanel QPushButton:hover, QFrame#SidebarPanel QToolButton:hover {{ background: {hover}; }}
    QFrame#Sidebar QPushButton:checked, QFrame#Sidebar QToolButton:checked, QFrame#SidebarPanel QPushButton:checked, QFrame#SidebarPanel QToolButton:checked {{ {selected} }}
    QFrame#Sidebar QPushButton[current="true"], QFrame#SidebarPanel QPushButton[current="true"] {{ {selected} }}
    QFrame#Sidebar QListWidget::item, QFrame#SidebarPanel QListWidget::item {{ border-radius: {radius}px; }}
    QFrame#Sidebar QListWidget::item:selected, QFrame#SidebarPanel QListWidget::item:selected {{ {selected} }}
    """


def _rgba(color: str, alpha: float) -> str:
    """A #rrggbb color as rgba(), since Qt reads 8-digit hex as #aarrggbb."""
    text = color.lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    try:
        r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
    except Exception:
        r, g, b = 111, 155, 255
    return f"rgba({r},{g},{b},{alpha})"


def files_overlay_qss(config: Any) -> str:
    """Extra list, grid and header rules for the active preset (empty for Hearth Dark or when off)."""
    if not bool(config.get(ENABLED_KEY, True)):
        return ""
    vid = settings_variant(config).variant_id
    if vid == "atlas":
        return ""
    from nookfm.design.parts import theme_is_dark

    dark = theme_is_dark(config)
    accent = str(config.get("appearance.accent_color", "") or "") or "#3584e4"
    idle = "rgba(255,255,255,0.10)" if dark else "rgba(0,0,0,0.07)"
    hover = "rgba(255,255,255,0.05)" if dark else "rgba(0,0,0,0.04)"
    soft = "rgba(255,255,255,0.16)" if dark else "rgba(0,0,0,0.10)"
    tint = _rgba(accent, 0.20)
    tint_edge = _rgba(accent, 0.45)
    # (item radius, selected item rule, header weight, header uppercase)
    spec = {
        "jux": (12, f"background: {tint}; color: inherit;", 700, "none", f"border: 1px solid {accent};"),
        "mix": (10, f"background: {tint}; color: inherit;", 700, "none", f"border: 1px solid {accent};"),
        "finder": (6, f"background: {soft}; color: inherit;", 500, "none", f"border: 1px solid {accent};"),
        "thunar": (0, f"background: {accent}; color: #ffffff;", 600, "none", ""),
        "dolphin": (3, f"background: {tint}; color: inherit;", 600, "none", f"border: 1px solid {accent};"),
        "explorer": (2, f"background: {tint}; color: inherit;", 400, "none", f"border: 1px solid {tint_edge};"),
    }.get(vid)
    if spec is None:
        return ""
    radius, selected, weight, _upper, grid_edge = spec
    return f"""
    QTreeView#FileList::item:selected {{ {selected} }}
    QListView#CompactList::item:selected {{ {selected} border-radius: {radius}px; }}
    QListView#FileGrid::item:selected {{ {selected} {grid_edge} border-radius: {radius + 4}px; }}
    QTreeView#FileList::item:hover {{ background: {hover}; }}
    QListView#FileGrid::item:hover, QListView#CompactList::item:hover {{ background: {hover}; border-radius: {radius}px; }}
    QTreeView#FileList QHeaderView::section {{ font-weight: {weight}; }}
    """


# ---- variants ----------------------------------------------------------------
# Every design can be shown in a few variants: its own colours, a dark or a light
# version, or one of five accent colours. A variant only writes the theme and the
# accent; layout, density and parts stay as the design set them.
VARIANT_KEY = "appearance.design_variant"
VARIANTS_ENABLED_KEY = "design.variants"

_DARK_THEME = {"thunar": "Graphite", "dolphin": "Nook Dark", "explorer": "Nook Dark"}
_LIGHT_THEME = {"thunar": "Nook Light", "dolphin": "Nook Light", "explorer": "Arctic"}
_ACCENTS = (
    ("blue", "Blue accent", "#4c8dff"),
    ("green", "Green accent", "#3fb27f"),
    ("violet", "Violet accent", "#9b7bff"),
    ("rose", "Rose accent", "#f0668a"),
    ("amber", "Amber accent", "#f2a33a"),
)


def variant_choices() -> list[tuple[str, str]]:
    return [("default", "Design colours"), ("dark", "Dark"), ("light", "Light")] + [(i, label) for i, label, _c in _ACCENTS]


def variant_values(preset_id: str, variant_id: str) -> dict[str, Any]:
    """The theme and accent a variant writes for a design. Empty for an unknown id."""
    preset = get_preset(preset_id)
    if preset is None:
        return {}
    base_theme = preset.values.get("appearance.theme", "Hearth Dark")
    base_accent = preset.values.get("appearance.accent_color", "")
    if variant_id == "default":
        return {"appearance.theme": base_theme, "appearance.accent_color": base_accent}
    if variant_id == "dark":
        return {"appearance.theme": _DARK_THEME.get(preset_id, "Hearth Dark"), "appearance.accent_color": base_accent}
    if variant_id == "light":
        return {"appearance.theme": _LIGHT_THEME.get(preset_id, "Hearth Light"), "appearance.accent_color": base_accent}
    for ident, _label, colour in _ACCENTS:
        if ident == variant_id:
            return {"appearance.theme": base_theme, "appearance.accent_color": colour}
    return {}


def apply_variant(config: Any, variant_id: str, preset_id: str | None = None) -> int:
    values = variant_values(preset_id or current_preset(config), variant_id)
    if not values:
        return 0
    with _batch(config):
        for key, value in values.items():
            config.set(key, value, save=False)
        config.set(VARIANT_KEY, variant_id, save=True)
    return len(values)
