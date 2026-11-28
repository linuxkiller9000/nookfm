"""nice-l design tokens: colors, typography, spacing, radii, shadows, and animations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ColorTokens:
    bg_window: str
    bg_sidebar: str
    bg_surface: str
    bg_surface_alt: str
    bg_elevated: str
    bg_input: str
    bg_hover: str
    bg_selected: str
    bg_selected_inactive: str
    border_subtle: str
    border_strong: str
    border_focus: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str
    accent: str
    accent_hover: str
    accent_subtle: str
    success: str
    warning: str
    danger: str
    info: str
    shadow_color: str
    is_dark: bool = True


@dataclass(frozen=True)
class TypographyTokens:
    font_family: str = "Sans Serif"
    mono_family: str = "Monospace"
    size_xs: int = 8
    size_sm: int = 9
    size_base: int = 10
    size_md: int = 11
    size_lg: int = 13
    size_xl: int = 16


@dataclass(frozen=True)
class SpacingTokens:
    xs: int = 4
    sm: int = 6
    md: int = 10
    lg: int = 14
    xl: int = 20
    row_height: int = 30
    compact_row_height: int = 22
    icon_sm: int = 16
    icon_md: int = 20
    icon_lg: int = 56
    grid_spacing: int = 10


@dataclass(frozen=True)
class RadiusTokens:
    sm: int = 4
    md: int = 6
    lg: int = 8
    xl: int = 12


@dataclass(frozen=True)
class AnimationTokens:
    fast_ms: int = 90
    normal_ms: int = 160
    slow_ms: int = 240
    reduced_motion: bool = False


@dataclass(frozen=True)
class DensityProfile:
    name: str
    row_height: int
    compact_row_height: int
    padding_v: int
    padding_h: int
    grid_spacing: int


DENSITY_PROFILES: dict[str, DensityProfile] = {
    "compact": DensityProfile("compact", row_height=24, compact_row_height=19, padding_v=3, padding_h=6, grid_spacing=6),
    "comfortable": DensityProfile("comfortable", row_height=30, compact_row_height=23, padding_v=5, padding_h=10, grid_spacing=10),
    "spacious": DensityProfile("spacious", row_height=36, compact_row_height=27, padding_v=7, padding_h=14, grid_spacing=14),
}


@dataclass
class DesignTokens:
    name: str
    colors: ColorTokens
    typography: TypographyTokens = field(default_factory=TypographyTokens)
    spacing: SpacingTokens = field(default_factory=SpacingTokens)
    radii: RadiusTokens = field(default_factory=RadiusTokens)
    animations: AnimationTokens = field(default_factory=AnimationTokens)
    density: str = "comfortable"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
