"""Lightweight video and audio metadata probing via ffprobe."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


def format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:d}:{s:02d}"


def inspect_media(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"available": False, "note": "Install ffmpeg (includes ffprobe) for media metadata"}

    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=4.0,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return {}
        data = json.loads(proc.stdout)
    except Exception:
        return {}

    fmt = data.get("format", {}) or {}
    streams = data.get("streams", []) or []
    tags = {str(k).lower(): str(v) for k, v in (fmt.get("tags") or {}).items()}
    info: dict[str, Any] = {"available": True}

    if fmt.get("duration"):
        try:
            dur = float(fmt["duration"])
            info["duration_seconds"] = dur
            info["duration"] = format_duration(dur)
        except ValueError:
            pass
    if fmt.get("bit_rate"):
        try:
            info["bitrate_kbps"] = int(fmt["bit_rate"]) // 1000
        except ValueError:
            pass

    for stream in streams:
        ctype = stream.get("codec_type")
        if ctype == "video" and "video_codec" not in info:
            info["video_codec"] = stream.get("codec_name", "")
            if stream.get("width") and stream.get("height"):
                info["width"] = int(stream["width"])
                info["height"] = int(stream["height"])
            fps_raw = stream.get("r_frame_rate", "")
            if "/" in fps_raw:
                num, den = fps_raw.split("/", 1)
                try:
                    if float(den) > 0:
                        info["fps"] = round(float(num) / float(den), 2)
                except ValueError:
                    pass
        elif ctype == "audio" and "audio_codec" not in info:
            info["audio_codec"] = stream.get("codec_name", "")
            if stream.get("sample_rate"):
                info["sample_rate"] = f"{stream['sample_rate']} Hz"
            if stream.get("channels"):
                info["channels"] = int(stream["channels"])

    for tag_key in ("title", "artist", "album", "date", "genre"):
        if tag_key in tags and tags[tag_key]:
            info[tag_key] = tags[tag_key]
    return info
