"""Conversion presets and persistent user preset storage."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from nookfm.core.paths import AppPaths


@dataclass
class ConversionPreset:
    name: str
    output_format: str
    quality_preset: str = "balanced"
    custom_quality: int | None = None
    resolution: str = ""
    fps: float | None = None
    audio_bitrate: str = ""
    preserve_metadata: bool = True
    preserve_transparency: bool = True


BUILTIN_PRESETS: list[ConversionPreset] = [
    ConversionPreset("WebP Balanced (82%)", "webp", "balanced", 82),
    ConversionPreset("PNG Lossless", "png", "high", 95),
    ConversionPreset("JPEG Compact (78%)", "jpg", "fast", 78),
    ConversionPreset("MP4 H.264 720p", "mp4", "balanced", None, "1280x720", 30.0, "160k"),
    ConversionPreset("MP3 192 kbps", "mp3", "balanced", None, "", None, "192k"),
    ConversionPreset("OPUS 128 kbps", "opus", "balanced", None, "", None, "128k"),
    ConversionPreset("Animated GIF (480px)", "gif", "balanced", None, "480x-1", 12.0),
    ConversionPreset("TAR.GZ Archive", "tar.gz", "balanced"),
]


class PresetStore:
    def __init__(self, paths: AppPaths) -> None:
        self._file = paths.presets_file

    def list_presets(self) -> list[ConversionPreset]:
        presets = list(BUILTIN_PRESETS)
        if self._file.is_file():
            try:
                raw = json.loads(self._file.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    for item in raw:
                        if isinstance(item, dict) and "name" in item and "output_format" in item:
                            presets.append(ConversionPreset(**item))
            except Exception:
                pass
        return presets

    def save_preset(self, preset: ConversionPreset) -> None:
        existing: list[dict[str, Any]] = []
        if self._file.is_file():
            try:
                raw = json.loads(self._file.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    existing = [p for p in raw if p.get("name") != preset.name]
            except Exception:
                existing = []
        existing.append(asdict(preset))
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")

    def delete_preset(self, name: str) -> None:
        if not self._file.is_file():
            return
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                filtered = [p for p in raw if p.get("name") != name]
                self._file.write_text(json.dumps(filtered, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
