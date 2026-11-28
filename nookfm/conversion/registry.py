"""Modular conversion engine contracts, capability reporting, and registry."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from nookfm.tasks.manager import TaskContext


@dataclass
class ConversionOptions:
    output_format: str
    output_dir: Optional[Path] = None
    quality_preset: str = "balanced"  # "fast", "balanced", "high"
    custom_quality: Optional[int] = None  # 1..100 for images, CRF or bitrate hint
    resolution: str = ""  # e.g., "1280x720" or "1920x1080"
    fps: Optional[float] = None
    video_codec: str = ""
    audio_codec: str = ""
    audio_bitrate: str = ""  # e.g., "192k"
    preserve_metadata: bool = True
    preserve_transparency: bool = True
    background_color: str = "#ffffff"
    gif_fps: int = 12
    gif_width: int = 480
    pdf_pages: str = ""  # e.g., "1-3" or "1"
    naming_pattern: str = "{stem}_converted"
    collision_policy: str = "rename"  # "rename", "skip", "overwrite"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConversionResult:
    source: Path
    outputs: list[Path]
    engine_id: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class EngineStatus:
    engine_id: str
    name: str
    available: bool
    binary_path: str
    supported_inputs: set[str]
    supported_outputs: set[str]
    arch_install_hint: str
    details: str = ""


class ConversionEngine(ABC):
    engine_id: str = ""
    display_name: str = ""
    arch_install_hint: str = ""

    @abstractmethod
    def detect(self) -> EngineStatus:
        """Probe actual local tool/library capabilities without installing anything."""

    @abstractmethod
    def supports(self, src_ext: str, dst_ext: str) -> bool:
        ...

    @abstractmethod
    def supported_targets_for(self, src_ext: str) -> list[str]:
        ...

    @abstractmethod
    def convert(
        self,
        source: Path,
        temp_output: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> list[Path]:
        """Run conversion into temp_output (or sibling temp files) and return created temp paths."""


class EngineRegistry:
    """Holds built-in and plugin conversion engines with cached capability probing."""

    def __init__(self) -> None:
        self._engines: list[ConversionEngine] = []
        self._statuses: dict[str, EngineStatus] = {}

    def register(self, engine: ConversionEngine) -> None:
        self._engines.append(engine)
        self._statuses[engine.engine_id] = engine.detect()

    def refresh_capabilities(self) -> list[EngineStatus]:
        statuses: list[EngineStatus] = []
        for eng in self._engines:
            st = eng.detect()
            self._statuses[eng.engine_id] = st
            statuses.append(st)
        return statuses

    def statuses(self) -> list[EngineStatus]:
        return [self._statuses.get(e.engine_id) or e.detect() for e in self._engines]

    def find_engine(self, src_ext: str, dst_ext: str) -> Optional[ConversionEngine]:
        s = src_ext.lower().lstrip(".")
        d = dst_ext.lower().lstrip(".")
        for eng in self._engines:
            if eng.supports(s, d):
                return eng
        return None

    def targets_for_extension(self, src_ext: str) -> list[str]:
        s = src_ext.lower().lstrip(".")
        targets: list[str] = []
        seen: set[str] = set()
        for eng in self._engines:
            for t in eng.supported_targets_for(s):
                if t not in seen:
                    seen.add(t)
                    targets.append(t)
        return targets

    def explain_missing_support(self, src_ext: str, dst_ext: str) -> str:
        hints = [
            f"- {st.name}: {st.arch_install_hint}"
            for st in self.statuses()
            if not st.available and st.arch_install_hint
        ]
        base = f"No installed engine supports converting '.{src_ext}' to '.{dst_ext}'."
        if hints:
            return base + "\n\nOptional Arch Linux engines not currently detected:\n" + "\n".join(hints)
        return base
