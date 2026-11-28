"""Image conversion engine using ImageMagick (magick/convert) and optional Pillow."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from nookfm.conversion.registry import ConversionEngine, ConversionOptions, EngineStatus
from nookfm.tasks.manager import TaskContext

TARGET_IMAGE_FORMATS = ("png", "jpg", "jpeg", "webp", "avif", "bmp", "tiff", "gif", "ico", "heic", "heif", "svg")


class ImageConversionEngine(ConversionEngine):
    engine_id = "images"
    display_name = "ImageMagick / Pillow Image Engine"
    arch_install_hint = "sudo pacman -S imagemagick libheif libavif python-pillow"

    def __init__(self) -> None:
        self._magick_exe: Optional[str] = None
        self._has_pillow: bool = False
        self._im_read: set[str] = set()
        self._im_write: set[str] = set()
        self._pil_read: set[str] = set()
        self._pil_write: set[str] = set()
        self._detected = False

    def detect(self) -> EngineStatus:
        self._magick_exe = shutil.which("magick") or shutil.which("convert")
        self._im_read.clear()
        self._im_write.clear()
        self._pil_read.clear()
        self._pil_write.clear()

        if self._magick_exe:
            try:
                cmd = [self._magick_exe, "-list", "format"]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3.0, check=False)
                if proc.returncode == 0:
                    for line in proc.stdout.splitlines():
                        parts = line.split()
                        if len(parts) >= 3:
                            fmt_raw = parts[0].rstrip("*").lower()
                            mode = parts[2] if len(parts) > 2 else ""
                            # ImageMagick format line: FORMAT  MODULE  r+w...
                            for token in parts[1:4]:
                                if set(token) <= set("rw+-") and any(ch in token for ch in "rw"):
                                    mode = token
                                    break
                            norm = {"jpeg": "jpg", "tif": "tiff"}.get(fmt_raw, fmt_raw)
                            if norm in TARGET_IMAGE_FORMATS or fmt_raw in TARGET_IMAGE_FORMATS:
                                if "r" in mode:
                                    self._im_read.add(fmt_raw)
                                    self._im_read.add(norm)
                                if "w" in mode:
                                    self._im_write.add(fmt_raw)
                                    self._im_write.add(norm)
                    if "jpg" in self._im_read:
                        self._im_read.add("jpeg")
                    if "jpg" in self._im_write:
                        self._im_write.add("jpeg")
            except Exception:
                pass

        try:
            from PIL import Image

            self._has_pillow = True
            Image.init()
            for ext, fmt in Image.registered_extensions().items():
                clean = ext.lower().lstrip(".")
                if clean not in TARGET_IMAGE_FORMATS:
                    continue
                if fmt in Image.OPEN:
                    self._pil_read.add(clean)
                if fmt in Image.SAVE:
                    self._pil_write.add(clean)
        except Exception:
            self._has_pillow = False

        self._detected = True
        inputs = self._im_read | self._pil_read
        outputs = self._im_write | self._pil_write
        available = bool(self._magick_exe or self._has_pillow)
        details = []
        if self._magick_exe:
            details.append(f"ImageMagick: {self._magick_exe}")
        if self._has_pillow:
            details.append("Pillow: installed")
        return EngineStatus(
            engine_id=self.engine_id,
            name=self.display_name,
            available=available,
            binary_path=self._magick_exe or ("Pillow" if self._has_pillow else ""),
            supported_inputs=inputs,
            supported_outputs=outputs,
            arch_install_hint=self.arch_install_hint,
            details="; ".join(details) if details else "Neither ImageMagick nor Pillow detected",
        )

    def _ensure_detected(self) -> None:
        if not self._detected:
            self.detect()

    def supports(self, src_ext: str, dst_ext: str) -> bool:
        self._ensure_detected()
        s = src_ext.lower().lstrip(".")
        d = dst_ext.lower().lstrip(".")
        if s not in TARGET_IMAGE_FORMATS or d not in TARGET_IMAGE_FORMATS:
            return False
        if d == "svg":
            # Raster-to-SVG vectorization is not genuinely supported by Pillow/IM
            return False
        if self._magick_exe and s in self._im_read and d in self._im_write:
            return True
        if self._has_pillow and s in self._pil_read and d in self._pil_write:
            return True
        return False

    def supported_targets_for(self, src_ext: str) -> list[str]:
        return [fmt for fmt in TARGET_IMAGE_FORMATS if fmt != src_ext and self.supports(src_ext, fmt)]

    def convert(
        self,
        source: Path,
        temp_output: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> list[Path]:
        self._ensure_detected()
        s_ext = source.suffix.lower().lstrip(".")
        d_ext = options.output_format.lower().lstrip(".")
        if ctx:
            ctx.set_progress(None, f"Converting {source.name} -> .{d_ext}")

        quality = options.custom_quality
        if quality is None:
            quality = {"fast": 76, "balanced": 85, "high": 94}.get(options.quality_preset, 85)

        # Prefer ImageMagick when available for that pair (handles SVG, ICO, TIFF, AVIF well)
        if self._magick_exe and s_ext in self._im_read and d_ext in self._im_write:
            cmd = [self._magick_exe, str(source)]
            if not options.preserve_metadata:
                cmd.append("-strip")
            if d_ext in ("jpg", "jpeg", "bmp") or not options.preserve_transparency:
                cmd.extend(["-background", options.background_color, "-alpha", "remove", "-alpha", "off"])
            if options.resolution.strip():
                res = options.resolution.strip().lower().replace("×", "x")
                cmd.extend(["-resize", res])
            if d_ext == "ico" and not options.resolution.strip():
                cmd.extend(["-define", "icon:auto-resize=256,128,64,48,32,16"])
            cmd.extend(["-quality", str(quality), str(temp_output)])

            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if ctx:
                ctx.register_process(proc)
            _, err = proc.communicate()
            if ctx:
                ctx.unregister_process(proc)
            if proc.returncode != 0 or not temp_output.is_file():
                raise RuntimeError(err.strip() or f"ImageMagick failed converting to {d_ext}")
            return [temp_output]

        if self._has_pillow and s_ext in self._pil_read and d_ext in self._pil_write:
            from PIL import Image

            with Image.open(source) as img:
                if options.resolution.strip():
                    parts = options.resolution.strip().lower().replace("×", "x").split("x")
                    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                        img.thumbnail((int(parts[0]), int(parts[1])))
                if d_ext in ("jpg", "jpeg", "bmp") and img.mode in ("RGBA", "LA", "P"):
                    bg = Image.new("RGB", img.size, options.background_color)
                    rgba = img.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[-1])
                    img = bg
                save_kwargs: dict = {"quality": quality} if d_ext in ("jpg", "jpeg", "webp", "avif") else {}
                pil_fmt = {"jpg": "JPEG", "jpeg": "JPEG", "tif": "TIFF"}.get(d_ext, d_ext.upper())
                img.save(temp_output, format=pil_fmt, **save_kwargs)
            return [temp_output]

        raise RuntimeError(f"No available image engine supports .{s_ext} -> .{d_ext}")
