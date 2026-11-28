"""ffc ConversionManager: batch queue, safe temp files, naming patterns, and TaskManager integration."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Optional

from nookfm.conversion.archives import ArchiveConversionEngine
from nookfm.conversion.builtin_docs import BuiltinDocumentEngine
from nookfm.conversion.documents import DocumentConversionEngine
from nookfm.conversion.ffmpeg import FFmpegConversionEngine
from nookfm.conversion.images import ImageConversionEngine
from nookfm.conversion.presets import PresetStore
from nookfm.conversion.registry import (
    ConversionOptions,
    ConversionResult,
    EngineRegistry,
)
from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.filesystem.archives import detect_archive_format
from nookfm.filesystem.operations import unique_destination
from nookfm.tasks.manager import TaskContext, TaskManager
from nookfm.tasks.models import TaskRecord


class ConversionManager:
    """Orchestrates safe offline conversions registered with view-process."""

    def __init__(
        self,
        paths: AppPaths,
        config: ConfigManager,
        events: EventBus,
        tasks: TaskManager,
    ) -> None:
        self._paths = paths
        self._config = config
        self._events = events
        self._tasks = tasks
        self.registry = EngineRegistry()
        self.presets = PresetStore(paths)

        # Register modular engines
        self.registry.register(ImageConversionEngine())
        self.registry.register(FFmpegConversionEngine())
        self.registry.register(DocumentConversionEngine())
        # Always present, so text documents convert even without LibreOffice or Pandoc.
        self.registry.register(BuiltinDocumentEngine())
        self.registry.register(ArchiveConversionEngine())

    @staticmethod
    def source_extension(path: Path) -> str:
        arc = detect_archive_format(path)
        if arc:
            return arc
        if path.is_dir():
            return "dir"
        return path.suffix.lower().lstrip(".")

    def format_output_path(self, source: Path, options: ConversionOptions, page_tag: str = "") -> Path:
        out_dir = options.output_dir or source.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        fmt = options.output_format.lower().lstrip(".")
        stem = source.name[:-len(".tar.gz")] if source.name.lower().endswith(".tar.gz") else (
            source.name[:-len(".tar.xz")] if source.name.lower().endswith(".tar.xz") else source.stem
        )
        pattern = options.naming_pattern.strip() or "{stem}_converted"
        rendered = (
            pattern.replace("{stem}", stem)
            .replace("{name}", source.name)
            .replace("{format}", fmt)
        )
        if page_tag:
            rendered = f"{rendered}_{page_tag}"
        target = out_dir / f"{rendered}.{fmt}"
        # Never overwrite original source file
        if target.resolve() == source.resolve():
            target = out_dir / f"{rendered}_out.{fmt}"
        if target.exists():
            if options.collision_policy == "skip":
                raise FileExistsError(f"Output already exists (skipped): {target}")
            if options.collision_policy == "rename":
                target = unique_destination(target)
        return target

    def convert_sync(
        self,
        source: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> ConversionResult:
        src_ext = self.source_extension(source)
        dst_ext = options.output_format.lower().lstrip(".")
        engine = self.registry.find_engine(src_ext, dst_ext)
        if engine is None:
            raise RuntimeError(self.registry.explain_missing_support(src_ext, dst_ext))

        temp_base = Path(self._config.get("conversion.temp_dir", "") or str(self._paths.temp_dir))
        temp_base.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="nook_ffc_", dir=str(temp_base)) as tmp_dir:
            tmp_root = Path(tmp_dir)
            tmp_target = tmp_root / f"output.{dst_ext}"
            produced_temps = engine.convert(source, tmp_target, options, ctx=ctx)

            valid_temps = [p for p in produced_temps if p.is_file() and p.stat().st_size > 0]
            if not valid_temps:
                raise RuntimeError("Conversion produced no valid non-empty output file")

            final_outputs: list[Path] = []
            multi = len(valid_temps) > 1
            for idx, tmp_file in enumerate(valid_temps, 1):
                page_tag = f"p{idx:03d}" if multi else ""
                dest = self.format_output_path(source, options, page_tag=page_tag)
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.replace(tmp_file, dest)
                except OSError:
                    shutil.copy2(tmp_file, dest)
                final_outputs.append(dest)

            return ConversionResult(
                source=source,
                outputs=final_outputs,
                engine_id=engine.engine_id,
            )

    def submit_conversion(
        self,
        source: Path,
        options: ConversionOptions,
        on_done: Optional[Callable[[TaskRecord, object], None]] = None,
    ) -> TaskRecord:
        dst_ext = options.output_format.lower().lstrip(".")
        out_dir = options.output_dir or source.parent

        def _job(ctx: TaskContext) -> ConversionResult:
            res = self.convert_sync(source, options, ctx=ctx)
            if res.outputs:
                ctx.record.destination = str(res.outputs[0])
            self._events.emit("conversion.completed", res)
            return res

        return self._tasks.submit(
            operation="Convert",
            title=f"Convert {source.name} -> .{dst_ext}",
            fn=_job,
            source=str(source),
            destination=str(out_dir),
            category="convert",
            cancellable=True,
            pausable=False,
            retryable=True,
            indeterminate=True,
            metadata={"format": dst_ext},
            on_done=on_done,
        )


    # --- Quick convert: the right-click flow, no dialog -------------------
    QUICK_FORMAT_LABELS = {
        "jpg": "JPEG image",
        "jpeg": "JPEG image",
        "png": "PNG image",
        "webp": "WebP image",
        "gif": "GIF",
        "bmp": "Bitmap",
        "tiff": "TIFF",
        "pdf": "PDF",
        "mp4": "MP4 video",
        "mkv": "MKV video",
        "webm": "WebM video",
        "mov": "QuickTime video",
        "avi": "AVI video",
        "mp3": "MP3 audio",
        "wav": "WAV audio",
        "flac": "FLAC audio",
        "ogg": "OGG audio",
        "opus": "Opus audio",
        "m4a": "M4A audio",
        "txt": "Text",
        "docx": "Word document",
        "odt": "OpenDocument text",
        "md": "Markdown",
        "html": "HTML",
        "zip": "ZIP archive",
        "tar": "TAR archive",
        "tar.gz": "TAR.GZ archive",
        "7z": "7z archive",
    }

    ARCHIVE_TARGETS = {"zip", "tar", "tar.gz", "tar.xz", "7z", "gz", "bz2", "xz", "rar"}
    FORMAT_ALIASES = {"jpeg": "jpg"}
    TARGET_PREFERENCE = [
        "pdf", "png", "jpg", "webp", "gif", "heic", "avif", "bmp", "tiff", "ico",
        "mp4", "mkv", "webm", "mov", "avi", "mp3", "wav", "flac", "ogg", "opus", "m4a",
        "docx", "odt", "txt", "md", "html",
    ]

    def related_targets(self, path: Path) -> list[str]:
        """Formats this file can sensibly become, from the engines actually installed."""
        src_ext = self.source_extension(path)
        available = {st.engine_id for st in self.registry.statuses() if st.available}
        targets: list[str] = []
        for target in self.registry.targets_for_extension(src_ext):
            raw = str(target).lower().lstrip(".")
            if not raw or raw in self.ARCHIVE_TARGETS:
                continue
            t = self.FORMAT_ALIASES.get(raw, raw)
            if t == self.FORMAT_ALIASES.get(src_ext, src_ext) or t in targets:
                continue
            engine = self.registry.find_engine(src_ext, raw)
            if engine is None or engine.engine_id not in available:
                continue
            targets.append(t)
        rank = {name: idx for idx, name in enumerate(self.TARGET_PREFERENCE)}
        targets.sort(key=lambda t: (rank.get(t, len(rank)), t))
        return targets[:9]

    def quick_options(self, source: Path, target_format: str, *, collision_policy: str = "rename") -> ConversionOptions:
        """Sensible defaults from Settings, output right next to the source."""
        return ConversionOptions(
            output_format=target_format,
            output_dir=source.parent,
            quality_preset=str(self._config.get("conversion.quality_preset", "balanced")),
            naming_pattern=str(self._config.get("conversion.quick_naming_pattern", "{stem}")),
            collision_policy=collision_policy,
            preserve_metadata=bool(self._config.get("conversion.preserve_metadata", True)),
            preserve_transparency=bool(self._config.get("conversion.preserve_transparency", True)),
            gif_fps=int(self._config.get("conversion.gif_fps", 12)),
            gif_width=int(self._config.get("conversion.gif_width", 480)),
        )

    def quick_target_path(self, source: Path, target_format: str) -> Path:
        """The path the conversion would write to, before any clash is resolved."""
        options = self.quick_options(source, target_format, collision_policy="overwrite")
        return self.format_output_path(source, options)

    def submit_batch(
        self,
        items: list[tuple[Path, ConversionOptions]],
        on_done: Optional[Callable[[TaskRecord, object], None]] = None,
    ) -> list[TaskRecord]:
        return [self.submit_conversion(src, opts, on_done=on_done) for src, opts in items]
