"""Archive conversion engine (pack files/folders or repack between archive formats)."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Optional

from nookfm.conversion.registry import ConversionEngine, ConversionOptions, EngineStatus
from nookfm.filesystem.archives import (
    available_archive_tools,
    create_archive,
    detect_archive_format,
    extract_archive,
)
from nookfm.tasks.manager import TaskContext

ARCHIVE_FORMATS = ("zip", "tar", "tar.gz", "tar.xz", "7z")


class ArchiveConversionEngine(ConversionEngine):
    engine_id = "archives"
    display_name = "Archive Engine (zip / tar / xz / 7z)"
    arch_install_hint = "sudo pacman -S 7zip unrar"

    def detect(self) -> EngineStatus:
        tools = available_archive_tools()
        outputs = {fmt for fmt in ARCHIVE_FORMATS if tools.get(fmt, False)}
        inputs = set(outputs) | ({"rar"} if tools.get("rar") else set()) | {"*"}
        return EngineStatus(
            engine_id=self.engine_id,
            name=self.display_name,
            available=True,
            binary_path="python stdlib (zipfile/tarfile)" + (" + 7z" if tools.get("7z") else ""),
            supported_inputs=inputs,
            supported_outputs=outputs,
            arch_install_hint=self.arch_install_hint,
            details="Built-in zip/tar/tar.gz/tar.xz" + ("; 7z available" if tools.get("7z") else "; 7z optional"),
        )

    def supports(self, src_ext: str, dst_ext: str) -> bool:
        d = dst_ext.lower().lstrip(".")
        tools = available_archive_tools()
        if d not in ARCHIVE_FORMATS or not tools.get(d, False):
            return False
        return True

    def supported_targets_for(self, src_ext: str) -> list[str]:
        tools = available_archive_tools()
        return [fmt for fmt in ARCHIVE_FORMATS if fmt != src_ext and tools.get(fmt, False)]

    def convert(
        self,
        source: Path,
        temp_output: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> list[Path]:
        dst_fmt = options.output_format.lower().lstrip(".")
        src_archive_fmt = detect_archive_format(source)
        if src_archive_fmt:
            # Repack archive safely via temporary extraction directory
            with tempfile.TemporaryDirectory(prefix="nookfm_repack_") as tmp_dir:
                extract_dir = Path(tmp_dir)
                extract_archive(source, extract_dir, ctx=ctx)
                children = list(extract_dir.iterdir())
                if not children:
                    raise RuntimeError("Source archive is empty")
                create_archive(children, temp_output, dst_fmt, ctx=ctx)
            return [temp_output]

        create_archive([source], temp_output, dst_fmt, ctx=ctx)
        return [temp_output]
