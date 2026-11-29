"""Media downloader for the built-in browser: audio or video from a link through yt-dlp.

Ported in spirit from the Yank MB3 downloader: the command builder, the title and progress parsing from the
tool's own output, and a Spotify route through spotdl when it is installed. Everything runs as separate
programs (yt-dlp, ffmpeg, spotdl), found on PATH. Nothing is bundled. Free tools only.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from PySide6.QtCore import QThread, Signal

AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
AUDIO_QUALITIES = ("128", "192", "256", "320", "best")
VIDEO_QUALITIES = ("best", "2160", "1440", "1080", "720", "480", "360")
VIDEO_FORMATS = ("mp4", "mkv", "webm")
TITLE_MARK = "__NOOK_TITLE__"


@dataclass
class DownloadRequest:
    url: str
    folder: str
    mode: str = "audio"  # "audio" or "video"
    audio_format: str = "mp3"
    audio_quality: str = "192"
    video_format: str = "mp4"
    video_quality: str = "1080"


@dataclass
class ToolStatus:
    yt_dlp: Optional[list] = None
    ffmpeg: bool = False
    spotdl: Optional[list] = None
    problems: list = field(default_factory=list)


def extract_urls(text: str) -> list[str]:
    matches = re.findall(r"https?://[^\s<>\"']+", text or "", flags=re.IGNORECASE)
    return [m.rstrip(".,;)") for m in matches if m.rstrip(".,;)")]


def is_spotify(url: str) -> bool:
    host = urlsplit(url).netloc.lower().split(":", 1)[0].removeprefix("www.")
    return host == "spotify.com" or host.endswith(".spotify.com")


def find_tool(name: str) -> Optional[list]:
    """The command that starts a tool: the program on PATH, or `python -m module` for yt-dlp/spotdl."""
    found = shutil.which(name)
    if found:
        return [found]
    module = {"yt-dlp": "yt_dlp", "spotdl": "spotdl"}.get(name)
    if module:
        try:
            import importlib.util

            if importlib.util.find_spec(module) is not None:
                return [sys.executable, "-m", module]
        except Exception:
            pass
    return None


def tool_status() -> ToolStatus:
    st = ToolStatus(yt_dlp=find_tool("yt-dlp"), ffmpeg=shutil.which("ffmpeg") is not None, spotdl=find_tool("spotdl"))
    if st.yt_dlp is None:
        st.problems.append("yt-dlp is not installed (pacman -S yt-dlp, or pip install yt-dlp).")
    if not st.ffmpeg:
        st.problems.append("ffmpeg is not installed (pacman -S ffmpeg). It is needed to convert audio and join video and sound.")
    return st


def build_command(req: DownloadRequest, tools: ToolStatus) -> tuple[Optional[list], str]:
    """(command, error). The error is a plain sentence when the download cannot start."""
    if not re.match(r"^https?://", req.url or "", re.IGNORECASE):
        return None, "Only http and https links can be downloaded."
    if is_spotify(req.url):
        if tools.spotdl is None:
            return None, "Spotify links need spotdl (pip install spotdl). It is optional."
        bitrate = "auto" if req.audio_quality == "best" else f"{req.audio_quality}k"
        fmt = req.audio_format if req.audio_format in AUDIO_FORMATS else "mp3"
        return tools.spotdl + ["download", req.url, "--output", req.folder, "--format", fmt, "--bitrate", bitrate], ""
    if tools.yt_dlp is None:
        return None, "yt-dlp is not installed (pacman -S yt-dlp, or pip install yt-dlp)."
    if not tools.ffmpeg:
        return None, "ffmpeg is not installed (pacman -S ffmpeg). It is needed to convert audio and join video and sound."
    base = tools.yt_dlp + ["--newline", "--no-playlist", "-P", req.folder, "--no-simulate", "--print", f"before_dl:{TITLE_MARK}%(title)s"]
    if req.mode == "video":
        height = req.video_quality
        if height == "best" or not height.isdigit():
            selector = "bv*+ba/b"
        else:
            selector = f"bv*[height<={height}]+ba/b[height<={height}]/b"
        fmt = req.video_format if req.video_format in VIDEO_FORMATS else "mp4"
        return base + ["-f", selector, "--merge-output-format", fmt, req.url], ""
    quality = "0" if req.audio_quality == "best" else f"{req.audio_quality}K"
    fmt = req.audio_format if req.audio_format in AUDIO_FORMATS else "mp3"
    return base + ["-x", "--audio-format", fmt, "--audio-quality", quality, req.url], ""


_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def parse_progress(line: str) -> Optional[int]:
    clean = line.strip()
    if not clean.startswith("[download]"):
        return None
    m = _PERCENT.search(clean)
    if not m:
        return None
    return max(0, min(100, round(float(m.group(1)))))


def parse_title(line: str) -> Optional[str]:
    if TITLE_MARK in line:
        title = line.split(TITLE_MARK, 1)[1].strip()
        return title[:180] or None
    m = re.search(r"Destination:\s*(.+)", line)
    if m:
        return Path(m.group(1).strip().strip('"')).stem[:180] or None
    return None


class DownloadWorker(QThread):
    """Runs one download and reports title, percent and the end result."""

    title = Signal(str)
    progress = Signal(int)
    finished_ok = Signal(bool, str)  # success, message

    def __init__(self, req: DownloadRequest, tools: Optional[ToolStatus] = None) -> None:
        super().__init__()
        self.req = req
        self._tools = tools
        self._proc: Optional[subprocess.Popen] = None
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def run(self) -> None:  # noqa: D401 - QThread entry
        tools = self._tools or tool_status()
        command, error = build_command(self.req, tools)
        if command is None:
            self.finished_ok.emit(False, error)
            return
        try:
            Path(self.req.folder).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.finished_ok.emit(False, f"Cannot create the folder: {exc}")
            return
        tail: list[str] = []
        try:
            self._proc = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1,
            )
        except OSError as exc:
            self.finished_ok.emit(False, f"Could not start the downloader: {exc}")
            return
        last = -1
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            tail.append(line.rstrip())
            tail = tail[-12:]
            name = parse_title(line)
            if name:
                self.title.emit(name)
            pct = parse_progress(line)
            if pct is not None and pct != last:
                last = pct
                self.progress.emit(pct)
        code = self._proc.wait()
        if self._cancel.is_set():
            self.finished_ok.emit(False, "Cancelled.")
        elif code == 0:
            self.progress.emit(100)
            self.finished_ok.emit(True, "Saved to " + self.req.folder)
        else:
            reason = next((t for t in reversed(tail) if t.strip().lower().startswith(("error", "[error")) or "ERROR" in t), "")
            self.finished_ok.emit(False, reason.strip() or f"The downloader stopped with code {code}.")
