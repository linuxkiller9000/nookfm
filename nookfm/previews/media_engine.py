"""Playback engine choice and media helpers for the preview player.

mpv plays more formats than QtMultimedia and handles subtitles, speed and
seeking better, but it is not installed everywhere. Everything here degrades:
the engine reports what it can do, the player falls back to QtMultimedia, and
then to still keyframes.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from nookfm.previews.mpv_backend import MpvCapabilities, detect_mpv_capabilities

VIDEO_EXTS = {
    ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".mpg", ".mpeg",
    ".ts", ".m2ts", ".wmv", ".flv", ".ogv", ".3gp",
}
AUDIO_EXTS = {
    ".mp3", ".flac", ".ogg", ".oga", ".opus", ".wav", ".m4a", ".aac",
    ".wma", ".aiff", ".aif", ".alac", ".mka",
}
SUBTITLE_EXTS = (".srt", ".vtt", ".ass", ".ssa", ".sub")

BACKEND_MPV = "mpv"
BACKEND_QT = "qt"
BACKEND_EXTERNAL = "external"

_NUM = re.compile(r"(\d+)")


def is_playable(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS or path.suffix.lower() in AUDIO_EXTS


def is_video_path(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS


def _natural_key(path: Path) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in _NUM.split(path.name)]


def find_subtitles(path: Path) -> list[Path]:
    """Subtitle files that belong to `path`: same name in the same folder, or a `subs` folder.

    Also picks up a language-tagged sibling such as `movie.en.srt`.
    """
    try:
        parent = path.parent
    except Exception:
        return []
    stem = path.stem.lower()
    found: list[Path] = []
    try:
        candidates = [p for p in parent.iterdir() if p.is_file() and p.suffix.lower() in SUBTITLE_EXTS]
    except OSError:
        return []
    for cand in candidates:
        c_stem = cand.stem.lower()
        if c_stem == stem or c_stem.startswith(stem + ".") or c_stem.startswith(stem + "-"):
            found.append(cand)
    for sub_dir in (parent / "subs", parent / "Subs", parent / "subtitles"):
        if not sub_dir.is_dir():
            continue
        try:
            for cand in sub_dir.iterdir():
                if cand.is_file() and cand.suffix.lower() in SUBTITLE_EXTS:
                    if cand.stem.lower().startswith(stem):
                        found.append(cand)
        except OSError:
            continue
    unique: list[Path] = []
    seen: set[str] = set()
    for item in sorted(found, key=_natural_key):
        key = str(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def sibling_media(path: Path) -> list[Path]:
    """Playable files in the same folder, in natural order, with `path` in the list."""
    try:
        entries = [p for p in path.parent.iterdir() if p.is_file() and is_playable(p)]
    except OSError:
        return [path]
    entries.sort(key=_natural_key)
    if path not in entries:
        entries.insert(0, path)
    return entries


def can_embed_video() -> bool:
    """mpv can draw inside the panel only on X11. Elsewhere it would open its own window, so Qt plays video."""
    try:
        from PySide6.QtGui import QGuiApplication

        name = QGuiApplication.platformName()
        if name:
            return name in ("xcb", "x11")
    except Exception:
        pass
    from nookfm.previews.mpv_backend import _is_x11_qt_platform

    return _is_x11_qt_platform()


def resolve_backend(pref: Optional[str], caps: Optional[MpvCapabilities] = None) -> str:
    """Map the `media.video_backend` setting to the engine that will actually be used."""
    choice = (pref or "auto").strip().lower()
    if choice == BACKEND_EXTERNAL:
        return BACKEND_EXTERNAL
    caps = caps or detect_mpv_capabilities()
    if choice == BACKEND_QT:
        return BACKEND_QT
    if caps.has_mpv:
        return BACKEND_MPV
    return BACKEND_QT


def backend_note(pref: Optional[str], caps: Optional[MpvCapabilities] = None) -> str:
    """One line for the settings page: what the current choice will do on this machine."""
    caps = caps or detect_mpv_capabilities()
    resolved = resolve_backend(pref, caps)
    if resolved == BACKEND_EXTERNAL:
        return "Files open in the system player; nothing plays inside NookFM."
    if resolved == BACKEND_MPV:
        return f"Playing inside NookFM with {caps.preferred_label}."
    choice = (pref or "auto").strip().lower()
    if choice == BACKEND_MPV:
        return "mpv is not installed here, so playback falls back to QtMultimedia."
    return "Playing inside NookFM with QtMultimedia (no mpv found on this machine)."


class MpvPlayback:
    """Thin adapter over the mpv clients with the commands the preview needs."""

    def __init__(
        self,
        caps: Optional[MpvCapabilities] = None,
        win_id: Optional[int] = None,
        on_position: Optional[Callable[[float, float], None]] = None,
        on_state: Optional[Callable[[bool], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._caps = caps or detect_mpv_capabilities()
        self._win_id = win_id
        self._on_position = on_position
        self._on_state = on_state
        self._on_error = on_error
        self._client: Any = None
        self._kind = ""
        self.video_mode = False
        self.loaded_path: Optional[Path] = None
        self.playing = False

    @property
    def available(self) -> bool:
        return self._caps.has_mpv

    @property
    def kind(self) -> str:
        return self._kind or self._caps.preferred_label

    def _make_client(self) -> Any:
        if self._caps.python_mpv:
            from nookfm.previews.mpv_backend import LibMpvClient

            self._kind = "libmpv"
            return LibMpvClient(
                win_id=self._win_id,
                on_position=self._on_position,
                on_state=self._on_state,
                on_error=self._on_error,
            )
        if self._caps.mpv_binary:
            from nookfm.previews.mpv_backend import MpvIpcClient

            self._kind = "mpv"
            return MpvIpcClient(
                self._caps.mpv_binary,
                win_id=self._win_id,
                on_position=self._on_position,
                on_state=self._on_state,
                on_error=self._on_error,
            )
        return None

    def start(self, is_video: bool) -> bool:
        if self._client is None:
            self._client = self._make_client()
        if self._client is None:
            return False
        self.video_mode = bool(is_video)
        try:
            return bool(self._client.ensure_started(is_video))
        except Exception as exc:
            if self._on_error:
                self._on_error(f"mpv could not start ({exc.__class__.__name__})")
            return False

    def load(
        self,
        path: Path,
        *,
        is_video: bool,
        start_paused: bool = True,
        subtitles: Iterable[Path] = (),
        loop: bool = False,
        volume: int = 75,
        muted: bool = False,
        speed: float = 1.0,
    ) -> bool:
        if not self.start(is_video):
            return False
        try:
            if not self._client.load_file(Path(path), bool(is_video), start_paused=start_paused):
                return False
            self.loaded_path = Path(path)
            self.set_loop(loop)
            self.set_volume(volume)
            self.set_muted(muted)
            self.set_speed(speed)
            self.add_subtitles(list(subtitles))
            self.playing = not start_paused
            return True
        except Exception as exc:
            if self._on_error:
                self._on_error(f"mpv refused this file ({exc.__class__.__name__})")
            return False

    def is_loaded(self, path: Optional[Path]) -> bool:
        return self.loaded_path is not None and path is not None and self.loaded_path == path

    def toggle_paused(self) -> bool:
        """Flip play/pause and return True when the file is now playing."""
        self.playing = not self.playing
        self.set_paused(not self.playing)
        return self.playing

    def set_paused(self, paused: bool) -> None:
        self.playing = not paused
        if self._client is not None:
            self._client.set_paused(paused)

    def seek(self, pos_s: float) -> None:
        if self._client is not None:
            self._client.seek_seconds(pos_s)

    def set_volume(self, volume_pct: int) -> None:
        if self._client is not None:
            self._client.set_volume(volume_pct)

    def set_muted(self, muted: bool) -> None:
        if self._client is not None:
            self._client.set_muted(muted)

    def set_speed(self, speed: float) -> None:
        if self._client is not None:
            self._client.set_speed(speed)

    def set_loop(self, loop: bool) -> None:
        self.command("set_property", "loop-file", "inf" if loop else "no")

    def add_subtitles(self, paths: Iterable[Path]) -> int:
        count = 0
        for sub in paths:
            if self.command("sub-add", str(sub), "select") is not None:
                count += 1
        return count

    def clear_subtitles(self) -> None:
        self.command("set_property", "sid", "no")

    def command(self, *args: Any) -> Any:
        if self._client is None:
            return None
        try:
            return self._client.command(*args)
        except Exception:
            return None

    def stop(self) -> None:
        self.playing = False
        if self._client is not None:
            try:
                self._client.stop()
            except Exception:
                pass

    def release(self) -> None:
        client = self._client
        self._client = None
        self.loaded_path = None
        self.playing = False
        if client is not None:
            try:
                client.release()
            except Exception:
                pass
