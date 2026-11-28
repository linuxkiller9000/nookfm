"""Interface symbols: Nerd Font glyphs, or plain text when those fonts are absent.

Emoji are not used anywhere in the interface. A glyph is drawn either from a
Nerd Font (when one is installed and the setting asks for it) or replaced with a
short plain-text label, so a machine without the font never shows empty boxes.
"""

from __future__ import annotations

from typing import Any

# name -> (nerd font codepoint, plain text fallback)
GLYPHS: dict[str, tuple[str, str]] = {
    "folder": ("\uf07b", ""),
    "folder_open": ("\uf07c", ""),
    "file": ("\uf15b", ""),
    "document": ("\uf0f6", ""),
    "music": ("\uf001", "Music"),
    "play": ("\uf04b", "Play"),
    "pause": ("\uf04c", "Pause"),
    "stop": ("\uf04d", "Stop"),
    "next": ("\uf051", "Next"),
    "prev": ("\uf048", "Prev"),
    "volume": ("\uf028", "Vol"),
    "mute": ("\uf026", "Mute"),
    "loop": ("\uf01e", "Loop"),
    "shuffle": ("\uf074", "Shuffle"),
    "fullscreen": ("\uf065", "Full"),
    "external": ("\uf08e", "Open"),
    "edit": ("\uf040", "Edit"),
    "pin": ("\uf08d", ""),
    "star": ("\uf005", ""),
    "flag": ("\uf024", ""),
    "bolt": ("\uf0e7", ""),
    "history": ("\uf1da", ""),
    "settings": ("\uf013", "Settings"),
    "menu": ("\uf0c9", "Menu"),
    "list": ("\uf03a", "List"),
    "grid": ("\uf009", "Grid"),
    "image": ("\uf03e", "Gallery"),
    "columns": ("\uf0db", "Columns"),
    "tree": ("\uf1de", "Tree"),
    "layout": ("\uf00b", "Layout"),
    "download": ("\uf019", ""),
    "refresh": ("\uf021", "Refresh"),
    "close": ("\uf00d", "x"),
    "arrow_left": ("\uf060", "Back"),
    "arrow_right": ("\uf061", "Next"),
    "arrow_up": ("\uf062", "Up"),
}

NERD_FONT_FAMILIES = (
    "Symbols Nerd Font",
    "Symbols Nerd Font Mono",
    "JetBrainsMono Nerd Font",
    "FiraCode Nerd Font",
    "Hack Nerd Font",
    "MesloLGS NF",
)

_style = "text"  # "text", "nerd" or "auto"


def nerd_font_installed() -> bool:
    """True when a Nerd Font family is actually available to Qt."""
    try:
        from PySide6.QtGui import QFontDatabase

        families = set(QFontDatabase.families())
    except Exception:
        return False
    return any(name in families for name in NERD_FONT_FAMILIES)


def set_style(style: str) -> None:
    global _style
    style = (style or "text").lower()
    _style = style if style in ("text", "nerd", "auto") else "text"


def current_style() -> str:
    return _style


def use_nerd() -> bool:
    if _style == "nerd":
        return nerd_font_installed()
    if _style == "auto":
        return nerd_font_installed()
    return False


def glyph(name: str, fallback: str | None = None) -> str:
    """The symbol for ``name`` in the current style. Never returns an emoji."""
    nerd, plain = GLYPHS.get(name, ("", ""))
    if fallback is not None:
        plain = fallback
    if use_nerd() and nerd:
        return nerd
    return plain


def apply_from_config(config: Any) -> None:
    try:
        style = config.get("icons.icon_style", None)
        if style is None:
            style = config.get("appearance.icon_style", "auto")
        set_style(str(style or "auto"))
    except Exception:
        set_style("text")
