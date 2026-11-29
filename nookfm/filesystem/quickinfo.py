"""Small helpers behind the type-specific quick actions (text and video)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional

TEXT_LIMIT = 1024 * 1024


def read_text_limited(path: Path, limit: int = TEXT_LIMIT) -> Optional[str]:
    """The file's text, or None when it is too large, binary or unreadable."""
    try:
        if path.stat().st_size > limit:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _duration(seconds: float) -> str:
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def format_video_summary(probe: dict, size_bytes: int) -> str:
    """One line such as '1920x1080, h264, 24 fps, 12:03, 48.0 MB' from ffprobe JSON."""
    streams = probe.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    parts: list[str] = []
    if video.get("width") and video.get("height"):
        parts.append(f"{video['width']}x{video['height']}")
    if video.get("codec_name"):
        parts.append(str(video["codec_name"]))
    rate = str(video.get("avg_frame_rate") or "")
    if "/" in rate:
        try:
            a, b = rate.split("/")
            if float(b):
                fps = float(a) / float(b)
                if fps > 0:
                    parts.append(f"{fps:.3g} fps")
        except ValueError:
            pass
    try:
        dur = float((probe.get("format") or {}).get("duration") or video.get("duration") or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if dur > 0:
        parts.append(_duration(dur))
    parts.append(f"{size_bytes / (1024 * 1024):.1f} MB")
    return ", ".join(parts)


def video_summary(path: Path, timeout: float = 6.0) -> Optional[str]:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=timeout,
        )
        probe = json.loads(out.stdout or "{}")
        return format_video_summary(probe, path.stat().st_size)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
