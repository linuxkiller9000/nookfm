"""Element styles: the shape of buttons, inputs, menus, tabs, checks, scrollbars and tooltips.

Independent of the colour theme and of the design preset. A preset picks a default, and
the choice in Settings > Appearance > Element style overrides it. Each style is a few
numbers; the sheet is generated from the theme's own colours and appended to the app
stylesheet, so there is one restyle and no per-widget work.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ELEMENT_KEY = "appearance.element_style"
DEFAULT_ELEMENT_STYLE = "default"


@dataclass(frozen=True)
class ElementStyle:
    style_id: str
    label: str
    description: str
    radius: int = 6
    pad_v: int = 5
    pad_h: int = 10
    border: int = 1
    fill: str = "solid"  # "solid", "flat", "outline", "glass"
    scroll: int = 10
    menu_pad_v: int = 6
    menu_pad_h: int = 20
    menu_radius: int = 8
    check_radius: int = 4
    tab_radius: int = 6


STYLES: list[ElementStyle] = [
    ElementStyle("default", "Theme default", "Whatever the colour theme draws, unchanged."),
    ElementStyle("flat", "Flat", "No borders on buttons, tint on hover, thin scrollbars.", 4, 5, 10, 0, "flat", 8, 5, 16, 4, 3, 4),
    ElementStyle("soft", "Soft rounded", "Large radii, roomy padding, pill-like checks and a round scrollbar.", 12, 7, 14, 1, "solid", 10, 7, 22, 12, 7, 10),
    ElementStyle("square", "Sharp square", "Right angles and firm 1 px borders everywhere.", 0, 5, 10, 1, "solid", 14, 5, 18, 0, 0, 0),
    ElementStyle("outlined", "Outlined", "Transparent fills and clear outlines that turn accent on hover.", 6, 5, 12, 2, "outline", 10, 6, 20, 6, 4, 6),
    ElementStyle("glass", "Light glass", "Faint translucent fills with hairlines, no blur or shadow effects.", 10, 6, 12, 1, "glass", 10, 6, 20, 10, 6, 8),
    ElementStyle("compact", "Compact", "Tight padding and small radii to fit more on screen.", 4, 2, 8, 1, "solid", 8, 3, 14, 4, 3, 3),
]
_BY_ID = {s.style_id: s for s in STYLES}


def element_style_ids() -> list[str]:
    return [s.style_id for s in STYLES]


def element_choices() -> list[tuple[str, str]]:
    return [(s.style_id, s.label) for s in STYLES]


def get_element_style(style_id: Any) -> ElementStyle:
    return _BY_ID.get(str(style_id or DEFAULT_ELEMENT_STYLE), _BY_ID[DEFAULT_ELEMENT_STYLE])


def current_element_style(config: Any) -> ElementStyle:
    """The style in force: Theme default whenever design presets are switched off."""
    if not bool(config.get("design.presets", True)):
        return _BY_ID[DEFAULT_ELEMENT_STYLE]
    return get_element_style(config.get(ELEMENT_KEY, DEFAULT_ELEMENT_STYLE))


def _rgba(color: str, alpha: float) -> str:
    text = str(color).lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    try:
        r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
    except Exception:
        r, g, b = 128, 128, 128
    return f"rgba({r},{g},{b},{alpha})"


def element_qss(config: Any, tokens: Any) -> str:
    """The overlay for the active element style; empty for Theme default."""
    st = current_element_style(config)
    if st.style_id == DEFAULT_ELEMENT_STYLE:
        return ""
    c = tokens.colors
    dark = bool(getattr(c, "is_dark", True))
    veil = _rgba("#ffffff" if dark else "#000000", 0.06 if st.fill == "glass" else 0.05)
    veil_hover = _rgba("#ffffff" if dark else "#000000", 0.12 if st.fill == "glass" else 0.09)
    edge = c.border_subtle if st.fill in ("flat", "glass") else c.border_strong
    if st.fill == "flat":
        btn_bg, btn_hover, btn_border = "transparent", veil_hover, "transparent"
    elif st.fill == "outline":
        btn_bg, btn_hover, btn_border = "transparent", _rgba(c.accent, 0.12), c.border_strong
    elif st.fill == "glass":
        btn_bg, btn_hover, btn_border = veil, veil_hover, edge
    else:
        btn_bg, btn_hover, btn_border = c.bg_elevated, c.bg_hover, edge
    bw = st.border
    hover_border = c.accent if st.fill == "outline" else btn_border
    s = st
    handle = _rgba(c.text_muted, 0.55)
    return f"""
/* element style: {s.style_id} */
QPushButton, QToolButton {{
    background-color: {btn_bg}; border: {bw}px solid {btn_border}; border-radius: {s.radius}px;
    padding: {s.pad_v}px {s.pad_h}px; color: {c.text_primary};
}}
QPushButton:hover, QToolButton:hover {{ background-color: {btn_hover}; border-color: {hover_border}; }}
QPushButton:pressed, QToolButton:pressed {{ background-color: {c.bg_selected}; }}
QPushButton:checked, QToolButton:checked {{ background-color: {_rgba(c.accent, 0.22)}; border-color: {c.accent}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c.text_muted}; }}
QPushButton#PrimaryButton {{ background-color: {c.accent}; color: {c.text_on_accent}; border-color: {c.accent}; }}
QPushButton#PrimaryButton:hover {{ background-color: {c.accent_hover}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    border: {max(1, bw)}px solid {c.border_strong if st.fill != "glass" else edge}; border-radius: {max(0, s.radius - 1)}px;
    padding: {max(1, s.pad_v - 1)}px {max(4, s.pad_h - 4)}px;
    background-color: {c.bg_input if st.fill not in ("glass", "outline") else veil};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {c.accent}; }}
QComboBox QAbstractItemView {{ border: 1px solid {c.border_strong}; border-radius: {s.menu_radius}px; selection-background-color: {c.bg_selected}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: {13 if s.pad_v <= 3 else 16}px; height: {13 if s.pad_v <= 3 else 16}px;
    border: {max(1, bw)}px solid {c.border_strong};
    background-color: {c.bg_input if st.fill != "outline" else "transparent"};
}}
QCheckBox::indicator {{ border-radius: {s.check_radius}px; }}
QRadioButton::indicator {{ border-radius: {8 if s.check_radius else 0}px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {c.accent}; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background-color: {c.accent}; border-color: {c.accent}; }}
QTabBar::tab {{
    padding: {s.pad_v}px {s.pad_h + 2}px; border-radius: {s.tab_radius}px; border: {bw if st.fill != "flat" else 0}px solid {edge};
    background-color: {btn_bg if st.fill != "solid" else c.bg_surface_alt}; color: {c.text_secondary};
}}
QTabBar::tab:selected {{ background-color: {c.bg_selected}; color: {c.text_primary}; }}
QTabBar::tab:hover:!selected {{ background-color: {btn_hover}; }}
QMenu {{ border: 1px solid {edge}; border-radius: {s.menu_radius}px; padding: {max(2, s.menu_pad_v - 2)}px; }}
QMenu::item {{ padding: {s.menu_pad_v}px {s.menu_pad_h}px {s.menu_pad_v}px {s.menu_pad_h - 8}px; border-radius: {max(0, s.menu_radius - 4)}px; }}
QMenu::separator {{ height: 1px; margin: 3px {s.menu_radius}px; }}
QToolTip {{ border: 1px solid {edge}; border-radius: {max(0, s.radius - 2)}px; padding: {max(2, s.pad_v - 1)}px {s.pad_h - 2}px; }}
QScrollBar:vertical {{ width: {s.scroll}px; margin: 0; border-radius: {s.radius if s.radius < 8 else s.scroll // 2}px; }}
QScrollBar:horizontal {{ height: {s.scroll}px; margin: 0; border-radius: {s.radius if s.radius < 8 else s.scroll // 2}px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background-color: {handle}; border-radius: {s.radius if s.radius < 8 else s.scroll // 2}px; min-height: 24px; min-width: 24px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background-color: {c.accent}; }}
QGroupBox {{ border: 1px solid {edge}; border-radius: {s.menu_radius}px; }}
QFrame#Card {{ border: 1px solid {edge}; border-radius: {s.menu_radius}px; {"background-color: " + veil + ";" if st.fill == "glass" else ""} }}
QTabWidget::pane {{ border: 1px solid {edge}; border-radius: {s.tab_radius}px; }}
QFrame#StatusBar, QFrame#StatusBarFrame {{ border-top: 1px solid {edge}; }}
QFrame#StatusBar QLabel, QFrame#StatusBarFrame QLabel {{ padding: {max(0, s.pad_v - 3)}px {max(2, s.pad_h - 6)}px; }}
QDialog QPushButton {{ min-width: {56 if s.pad_v <= 3 else 72}px; }}
QDialogButtonBox QPushButton {{ border-radius: {s.radius}px; }}
"""
