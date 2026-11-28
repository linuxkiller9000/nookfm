"""Lightweight image header and metadata inspector (no full-file RAM decode)."""

from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any


def inspect_image(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {}
    from nookfm.core.rust_bridge import load_rust_core

    rs = load_rust_core()
    if rs is not None:
        raw = dict(rs.inspect_image_header(str(path)))
        if "width" in raw and "height" in raw:
            info["width"] = int(raw["width"])
            info["height"] = int(raw["height"])
            if "format" in raw:
                info["format"] = raw["format"]
            if "animated_hint" in raw:
                info["animated_hint"] = True
            return info

    # 1. Pure-Python header parsing for PNG, GIF, JPEG (zero external deps, minimal RAM)
    try:
        with path.open("rb") as fh:
            head = fh.read(32)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
                w, h = struct.unpack(">II", head[16:24])
                info.update({"width": w, "height": h, "format": "PNG"})
                return info
            if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
                w, h = struct.unpack("<HH", head[6:10])
                info.update({"width": w, "height": h, "format": "GIF", "animated_hint": True})
                return info
            if head.startswith(b"\xff\xd8"):
                fh.seek(2)
                while True:
                    marker_bytes = fh.read(2)
                    if len(marker_bytes) < 2:
                        break
                    while marker_bytes[0] == 0xFF and marker_bytes[1] == 0xFF:
                        nxt = fh.read(1)
                        if not nxt:
                            break
                        marker_bytes = bytes([0xFF, nxt[0]])
                    if marker_bytes[0] != 0xFF:
                        break
                    marker = marker_bytes[1]
                    if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                        continue
                    seg_len_b = fh.read(2)
                    if len(seg_len_b) < 2:
                        break
                    seg_len = struct.unpack(">H", seg_len_b)[0]
                    if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB):
                        sof = fh.read(5)
                        if len(sof) == 5:
                            h, w = struct.unpack(">HH", sof[1:5])
                            info.update({"width": w, "height": h, "format": "JPEG"})
                            return info
                        break
                    fh.seek(max(0, seg_len - 2), 1)
    except OSError:
        pass

    # 2. Pillow fallback
    try:
        from PIL import Image

        with Image.open(path) as img:
            w, h = img.size
            info.update({"width": w, "height": h, "format": img.format or path.suffix.upper().lstrip(".")})
            if getattr(img, "is_animated", False):
                info["frames"] = getattr(img, "n_frames", 1)
            return info
    except Exception:
        pass

    # 3. ImageMagick identify fallback
    exe = shutil.which("identify")
    if exe:
        try:
            proc = subprocess.run([exe, "-format", "%w %h %m", f"{path}[0]"], capture_output=True, text=True, timeout=2.5, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                parts = proc.stdout.strip().split()
                if len(parts) >= 2:
                    info["width"] = int(parts[0])
                    info["height"] = int(parts[1])
                    if len(parts) >= 3:
                        info["format"] = parts[2]
        except Exception:
            pass
    return info
