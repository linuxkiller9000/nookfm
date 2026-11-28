"""FFmpeg audio, video, and animated GIF conversion engine with honest progress."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from nookfm.conversion.registry import ConversionEngine, ConversionOptions, EngineStatus
from nookfm.previews.video import inspect_media
from nookfm.tasks.manager import TaskContext

VIDEO_INPUTS = {"mp4", "mkv", "webm", "mov", "avi", "wmv", "flv", "mpeg", "mpg", "m4v", "ts", "gif"}
VIDEO_OUTPUTS = ("mp4", "mkv", "webm", "mov", "avi", "wmv", "flv", "mpeg", "gif")
AUDIO_INPUTS = {"mp3", "wav", "flac", "aac", "ogg", "opus", "m4a", "wma"}
AUDIO_OUTPUTS = ("mp3", "wav", "flac", "aac", "ogg", "opus", "m4a", "wma")

_MUXER_MAP = {
    "mp4": "mp4",
    "mkv": "matroska",
    "webm": "webm",
    "mov": "mov",
    "avi": "avi",
    "wmv": "asf",
    "flv": "flv",
    "mpeg": "mpeg",
    "gif": "gif",
    "mp3": "mp3",
    "wav": "wav",
    "flac": "flac",
    "aac": "adts",
    "ogg": "ogg",
    "opus": "opus",
    "m4a": "ipod",
    "wma": "asf",
}


class FFmpegConversionEngine(ConversionEngine):
    engine_id = "ffmpeg"
    display_name = "FFmpeg Media Engine"
    arch_install_hint = "sudo pacman -S ffmpeg"

    def __init__(self) -> None:
        self._ffmpeg: Optional[str] = None
        self._muxers: set[str] = set()
        self._encoders: set[str] = set()
        self._detected = False

    def detect(self) -> EngineStatus:
        self._ffmpeg = shutil.which("ffmpeg")
        self._muxers.clear()
        self._encoders.clear()
        if self._ffmpeg:
            try:
                p_mux = subprocess.run([self._ffmpeg, "-hide_banner", "-muxers"], capture_output=True, text=True, timeout=3.0, check=False)
                for line in p_mux.stdout.splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 2 and parts[0].startswith(("E", "DE")):
                        self._muxers.add(parts[1].lower())
                p_enc = subprocess.run([self._ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=3.0, check=False)
                for line in p_enc.stdout.splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 2 and len(parts[0]) == 6:
                        self._encoders.add(parts[1].lower())
            except Exception:
                pass

        self._detected = True
        supported_out: set[str] = set()
        if self._ffmpeg:
            for fmt, mux in _MUXER_MAP.items():
                if mux in self._muxers:
                    supported_out.add(fmt)

        return EngineStatus(
            engine_id=self.engine_id,
            name=self.display_name,
            available=bool(self._ffmpeg),
            binary_path=self._ffmpeg or "",
            supported_inputs=(VIDEO_INPUTS | AUDIO_INPUTS) if self._ffmpeg else set(),
            supported_outputs=supported_out,
            arch_install_hint=self.arch_install_hint,
            details=f"ffmpeg at {self._ffmpeg}" if self._ffmpeg else "ffmpeg binary not found",
        )

    def _ensure_detected(self) -> None:
        if not self._detected:
            self.detect()

    def supports(self, src_ext: str, dst_ext: str) -> bool:
        self._ensure_detected()
        if not self._ffmpeg:
            return False
        s = src_ext.lower().lstrip(".")
        d = dst_ext.lower().lstrip(".")
        mux = _MUXER_MAP.get(d)
        if not mux or mux not in self._muxers:
            return False
        if s in VIDEO_INPUTS and (d in VIDEO_OUTPUTS or d in AUDIO_OUTPUTS):
            return True
        if s in AUDIO_INPUTS and d in AUDIO_OUTPUTS:
            return True
        return False

    def supported_targets_for(self, src_ext: str) -> list[str]:
        s = src_ext.lower().lstrip(".")
        candidates = list(VIDEO_OUTPUTS) + list(AUDIO_OUTPUTS) if s in VIDEO_INPUTS else list(AUDIO_OUTPUTS)
        return [fmt for fmt in candidates if fmt != s and self.supports(s, fmt)]

    def convert(
        self,
        source: Path,
        temp_output: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> list[Path]:
        self._ensure_detected()
        if not self._ffmpeg:
            raise RuntimeError("ffmpeg is not installed (Arch: sudo pacman -S ffmpeg)")

        dst_ext = options.output_format.lower().lstrip(".")
        media_info = inspect_media(source)
        duration_sec = float(media_info.get("duration_seconds") or 0.0)

        cmd = [self._ffmpeg, "-y", "-hide_banner", "-nostdin", "-i", str(source)]

        if not options.preserve_metadata:
            cmd.extend(["-map_metadata", "-1"])

        if dst_ext == "gif":
            gif_fps = max(1, min(30, int(options.gif_fps or 12)))
            gif_w = max(64, int(options.gif_width or 480))
            vf = f"fps={gif_fps},scale={gif_w}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
            cmd.extend(["-vf", vf, "-loop", "0"])
        elif dst_ext in AUDIO_OUTPUTS:
            cmd.append("-vn")
            if options.audio_codec:
                cmd.extend(["-c:a", options.audio_codec])
            elif dst_ext == "opus" and "libopus" in self._encoders:
                cmd.extend(["-c:a", "libopus"])
            elif dst_ext == "aac":
                cmd.extend(["-c:a", "aac"])
            elif dst_ext == "mp3" and "libmp3lame" in self._encoders:
                cmd.extend(["-c:a", "libmp3lame"])
            bitrate = options.audio_bitrate or {"fast": "128k", "balanced": "192k", "high": "320k"}.get(options.quality_preset, "192k")
            if dst_ext not in ("wav", "flac"):
                cmd.extend(["-b:a", bitrate])
        else:
            # Video output
            if options.video_codec:
                cmd.extend(["-c:v", options.video_codec])
            elif dst_ext == "webm":
                if "libvpx-vp9" in self._encoders:
                    cmd.extend(["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "32"])
                elif "libvpx" in self._encoders:
                    cmd.extend(["-c:v", "libvpx"])
            elif dst_ext in ("mp4", "mkv", "mov") and "libx264" in self._encoders:
                preset = {"fast": "veryfast", "balanced": "medium", "high": "slow"}.get(options.quality_preset, "medium")
                crf = str(options.custom_quality) if options.custom_quality else {"fast": "26", "balanced": "22", "high": "18"}.get(options.quality_preset, "22")
                cmd.extend(["-c:v", "libx264", "-preset", preset, "-crf", crf])

            if options.resolution.strip():
                res = options.resolution.strip().lower().replace("×", ":").replace("x", ":")
                if ":" in res:
                    cmd.extend(["-vf", f"scale={res}"])
            if options.fps:
                cmd.extend(["-r", str(options.fps)])
            if options.audio_bitrate:
                cmd.extend(["-b:a", options.audio_bitrate])

        cmd.extend(["-progress", "pipe:1", "-nostats", str(temp_output)])

        if ctx:
            ctx.set_progress(0.0 if duration_sec > 0 else None, f"Converting {source.name} -> .{dst_ext}")

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if ctx:
            ctx.register_process(proc)
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                if ctx:
                    ctx.check_cancelled()
                if duration_sec > 0 and line.startswith("out_time_us="):
                    try:
                        us = int(line.split("=", 1)[1].strip())
                        frac = min(0.99, max(0.0, (us / 1_000_000.0) / duration_sec))
                        if ctx:
                            ctx.set_progress(frac, f"Converting {source.name} ({int(frac * 100)}%)")
                    except ValueError:
                        pass
            stderr = proc.stderr.read() if proc.stderr else ""
            rc = proc.wait()
            if rc != 0 or not temp_output.is_file():
                raise RuntimeError(stderr.strip() or f"ffmpeg failed (exit code {rc})")
        finally:
            if ctx:
                ctx.unregister_process(proc)
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
        return [temp_output]
