"""ffc — Universal Offline Conversion Center for NookFM."""

from __future__ import annotations

from nookfm.conversion.manager import ConversionManager
from nookfm.conversion.presets import ConversionPreset, PresetStore
from nookfm.conversion.registry import (
    ConversionEngine,
    ConversionOptions,
    ConversionResult,
    EngineStatus,
    EngineRegistry,
)

__all__ = [
    "ConversionEngine",
    "ConversionManager",
    "ConversionOptions",
    "ConversionPreset",
    "ConversionResult",
    "EngineRegistry",
    "EngineStatus",
    "PresetStore",
]
