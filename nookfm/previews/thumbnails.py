"""Low-latency, hardware-accelerated thumbnail and media keyframe cache for side-view & grid views."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from nookfm.core.config import ConfigManager
from nookfm.core.paths import AppPaths

_HWACCEL_PRIORITY: tuple[str, ...] = ("vaapi", "qsv", "vulkan", "cuda", "vdpau")
_HW_CAPS_CACHE: Optional["FfmpegHwCapabilities"] = None


@dataclass(frozen=True)
class FfmpegHwCapabilities:
    """Detected ffmpeg executable and supported hardware acceleration backends."""

    ffmpeg_path: Optional[str]
    available_hwaccels: tuple[str, ...]
    preferred_hwaccel: str

    @property
    def has_ffmpeg(self) -> bool:
        return bool(self.ffmpeg_path)


def detect_ffmpeg_hwaccel(refresh: bool = False) -> FfmpegHwCapabilities:
    """Probe `ffmpeg -hwaccels` once to pick low-overhead hardware decode acceleration."""
    global _HW_CAPS_CACHE
    if _HW_CAPS_CACHE is not None and not refresh:
        return _HW_CAPS_CACHE

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        caps = FfmpegHwCapabilities(None, (), "software")
        _HW_CAPS_CACHE = caps
        return caps

    detected: list[str] = []
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-hwaccels"],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                tok = line.strip().lower()
                if not tok or tok.startswith("hardware acceleration"):
                    continue
                detected.append(tok)
    except (OSError, subprocess.SubprocessError):
        detected = []

    preferred = "auto"
    for candidate in _HWACCEL_PRIORITY:
        if candidate in detected:
            preferred = candidate
            break

    caps = FfmpegHwCapabilities(
        ffmpeg_path=ffmpeg_bin,
        available_hwaccels=tuple(detected),
        preferred_hwaccel=preferred,
    )
    _HW_CAPS_CACHE = caps
    return caps


def build_ffmpeg_thumbnail_cmd(
    ffmpeg_bin: str,
    src: Path,
    dst: Path,
    size_px: int,
    *,
    seek_sec: float = 2.0,
    hwaccel: str = "auto",
    fast_keyframe: bool = True,
) -> list[str]:
    """Construct a low-latency, bounded-RAM ffmpeg command for single-frame thumbnail extraction."""
    cmd: list[str] = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y"]
    if hwaccel and hwaccel not in ("none", "software"):
        if hwaccel == "vaapi":
            render_dev = Path("/dev/dri/renderD128")
            if render_dev.exists():
                cmd.extend(["-hwaccel", "vaapi", "-hwaccel_device", str(render_dev)])
            else:
                cmd.extend(["-hwaccel", "auto"])
        else:
            cmd.extend(["-hwaccel", hwaccel])

    if seek_sec > 0.0:
        cmd.extend(["-ss", f"{seek_sec:.2f}"])
    if fast_keyframe:
        cmd.extend(["-skip_frame", "nokey", "-noaccurate_seek"])

    cmd.extend(
        [
            "-i",
            str(src),
            "-frames:v",
            "1",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            f"scale={max(64, int(size_px))}:-2:force_original_aspect_ratio=decrease:flags=fast_bilinear",
            "-threads",
            "2",
            str(dst),
        ]
    )
    return cmd


class ThumbnailCache:
    """Lazy, bounded thumbnail generator and disk cache with hardware-accelerated ffmpeg frames."""

    def __init__(self, paths: AppPaths, config: ConfigManager) -> None:
        self._dir = paths.thumbnails_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self._config = config
        self._lock = threading.RLock()
        self._mem_lru: OrderedDict[str, Path] = OrderedDict()
        self._generated_since_evict = 0

    def cache_key(self, path: Path, size_px: int, extra: str = "") -> str:
        try:
            st = path.stat()
            token = f"{path.resolve()}:{st.st_mtime_ns}:{st.st_size}:{size_px}:{extra}"
        except OSError:
            token = f"{path}:{size_px}:{extra}"
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def get_cached(self, path: Path, size_px: int = 128, extra: str = "") -> Optional[Path]:
        key = self.cache_key(path, size_px, extra=extra)
        with self._lock:
            cached = self._mem_lru.get(key)
            if cached is not None and cached.is_file():
                self._mem_lru.move_to_end(key)
                return cached
        out = self._dir / f"{key}.png"
        if out.is_file():
            self._remember(key, out)
            return out
        return None

    def _remember(self, key: str, out: Path) -> None:
        with self._lock:
            self._mem_lru[key] = out
            self._mem_lru.move_to_end(key)
            while len(self._mem_lru) > 256:
                self._mem_lru.popitem(last=False)

    def _commit_tmp(self, key: str, tmp: Path, out: Path) -> Optional[Path]:
        if tmp.is_file() and tmp.stat().st_size > 0:
            os.replace(tmp, out)
            self._remember(key, out)
            should_evict = False
            with self._lock:
                self._generated_since_evict += 1
                if self._generated_since_evict >= 25:
                    self._generated_since_evict = 0
                    should_evict = True
            if should_evict:
                self.evict_if_needed()
            return out
        return None

    def generate_thumbnail(self, path: Path, category: str, size_px: int = 128) -> Optional[Path]:
        if not self._config.get("files.generate_thumbnails", True):
            return None
        max_bytes = int(self._config.get("files.max_thumbnail_mb", 25)) * 1024 * 1024
        try:
            if path.stat().st_size > max_bytes and category == "image":
                return None
        except OSError:
            return None

        existing = self.get_cached(path, size_px)
        if existing is not None:
            return existing

        key = self.cache_key(path, size_px)
        out = self._dir / f"{key}.png"
        tmp = self._dir / f".tmp_{os.getpid()}_{key}.png"

        try:
            ok = False
            if category == "image":
                ok = self._thumb_image(path, tmp, size_px)
            elif category == "video":
                ok = self._thumb_video(path, tmp, size_px, seek_sec=2.0)
            elif category == "pdf":
                ok = self._thumb_pdf(path, tmp, size_px)
            elif category == "audio":
                ok = self._thumb_audio_cover(path, tmp, size_px)

            if ok:
                return self._commit_tmp(key, tmp, out)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        return None

    def extract_video_frame_at(
        self,
        path: Path,
        seconds: float,
        size_px: int = 320,
    ) -> Optional[Path]:
        """Extract and cache a single hardware-accelerated keyframe thumbnail at `seconds`."""
        bucket = round(max(0.0, float(seconds)), 1)
        extra = f"frame@{bucket:.1f}"
        existing = self.get_cached(path, size_px, extra=extra)
        if existing is not None:
            return existing

        key = self.cache_key(path, size_px, extra=extra)
        out = self._dir / f"{key}.png"
        tmp = self._dir / f".tmp_{os.getpid()}_{key}.png"
        try:
            if self._thumb_video(path, tmp, size_px, seek_sec=bucket, fallback_zero=bucket <= 0.5):
                return self._commit_tmp(key, tmp, out)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        return None

    def generate_video_storyboard(
        self,
        path: Path,
        duration_sec: float,
        *,
        count: int = 5,
        size_px: int = 200,
    ) -> list[tuple[float, Path]]:
        """Generate `count` evenly spaced cached keyframe thumbnails for scrub-bar previews."""
        dur = max(0.0, float(duration_sec))
        if dur <= 1.0:
            single = self.extract_video_frame_at(path, 0.0, size_px=size_px)
            return [(0.0, single)] if single else []

        steps = max(2, min(8, count))
        stamps = [round(dur * ((idx + 0.5) / steps), 1) for idx in range(steps)]
        frames: list[tuple[float, Path]] = []
        for ts in stamps:
            thumb = self.extract_video_frame_at(path, ts, size_px=size_px)
            if thumb is not None:
                frames.append((ts, thumb))
        return frames

    def extract_audio_cover(self, path: Path, size_px: int = 240) -> Optional[Path]:
        """Extract cached album art or compact waveform bar preview for audio files."""
        return self.generate_thumbnail(path, "audio", size_px=size_px)

    def _thumb_image(self, src: Path, dst: Path, size_px: int) -> bool:
        try:
            from PIL import Image

            with Image.open(src) as img:
                img.thumbnail((size_px, size_px))
                img.save(dst, "PNG")
            return True
        except Exception:
            pass

        exe = shutil.which("magick") or shutil.which("convert")
        if exe:
            proc = subprocess.run(
                [exe, f"{src}[0]", "-auto-orient", "-thumbnail", f"{size_px}x{size_px}>", str(dst)],
                capture_output=True,
                timeout=6.0,
                check=False,
            )
            if proc.returncode == 0 and dst.is_file():
                return True

        try:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QImage

            img = QImage(str(src))
            if not img.isNull():
                scaled = img.scaled(size_px, size_px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                return scaled.save(str(dst), "PNG")
        except Exception:
            pass
        return False

    def _thumb_video(
        self,
        src: Path,
        dst: Path,
        size_px: int,
        *,
        seek_sec: float = 2.0,
        fallback_zero: bool = True,
    ) -> bool:
        caps = detect_ffmpeg_hwaccel()
        if not caps.ffmpeg_path:
            return False

        seeks = [seek_sec]
        if fallback_zero and seek_sec > 0.0:
            seeks.append(0.0)

        hw_modes = [caps.preferred_hwaccel, "auto", "software"]
        seen_hw: list[str] = []
        for hw in hw_modes:
            if hw not in seen_hw:
                seen_hw.append(hw)

        for seek in seeks:
            for hw in seen_hw:
                cmd = build_ffmpeg_thumbnail_cmd(
                    caps.ffmpeg_path,
                    src,
                    dst,
                    size_px,
                    seek_sec=seek,
                    hwaccel=hw,
                    fast_keyframe=True,
                )
                try:
                    proc = subprocess.run(cmd, capture_output=True, timeout=6.0, check=False)
                except (OSError, subprocess.SubprocessError):
                    continue
                if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
                    return True
        return False

    def _thumb_audio_cover(self, src: Path, dst: Path, size_px: int) -> bool:
        caps = detect_ffmpeg_hwaccel()
        if not caps.ffmpeg_path:
            return False
        # First attempt: extract embedded album cover stream cleanly
        cover_cmd = [
            caps.ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-an",
            "-frames:v",
            "1",
            "-vf",
            f"scale={size_px}:-2:force_original_aspect_ratio=decrease",
            str(dst),
        ]
        try:
            proc = subprocess.run(cover_cmd, capture_output=True, timeout=4.0, check=False)
            if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass

        # Fallback: generate compact static waveform thumbnail via ffmpeg (zero continuous CPU)
        wave_cmd = [
            caps.ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-filter_complex",
            f"showwavespic=s={max(180, size_px)}x72:colors=#38bdf8",
            "-frames:v",
            "1",
            str(dst),
        ]
        try:
            proc = subprocess.run(wave_cmd, capture_output=True, timeout=5.0, check=False)
            return proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _thumb_pdf(self, src: Path, dst: Path, size_px: int) -> bool:
        pdftoppm = shutil.which("pdftoppm")
        if not pdftoppm:
            return False
        prefix = dst.with_suffix("")
        proc = subprocess.run(
            [pdftoppm, "-png", "-f", "1", "-l", "1", "-singlefile", "-scale-to", str(size_px), str(src), str(prefix)],
            capture_output=True,
            timeout=8.0,
            check=False,
        )
        return proc.returncode == 0 and dst.is_file()

    def cache_size_bytes(self) -> int:
        total = 0
        for p in self._dir.glob("*.png"):
            try:
                total += p.stat().st_size
            except OSError:
                pass
        return total

    def clear(self) -> int:
        self._mem_lru.clear()
        removed = 0
        for p in self._dir.glob("*"):
            try:
                if p.is_file():
                    p.unlink()
                    removed += 1
            except OSError:
                pass
        return removed

    def evict_if_needed(self) -> int:
        max_bytes = int(self._config.get("advanced.thumbnail_cache_mb", 120)) * 1024 * 1024
        files = []
        total = 0
        for p in self._dir.glob("*.png"):
            try:
                st = p.stat()
                total += st.st_size
                files.append((st.st_atime, st.st_size, p))
            except OSError:
                pass
        if total <= max_bytes:
            return 0
        files.sort(key=lambda item: item[0])
        evicted = 0
        for _, sz, p in files:
            if total <= max_bytes * 0.8:
                break
            try:
                p.unlink()
                total -= sz
                evicted += 1
            except OSError:
                pass
        return evicted
