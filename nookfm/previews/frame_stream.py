"""Preview video through an ffmpeg pipe: ffmpeg decodes, scales and rate-limits, the UI only paints small frames.

Qt's own video path converts every full-size frame to RGB on the UI thread (6 ms for 1080p on a fast machine,
several times that on an old laptop), which made the Space preview choppy. Here ffmpeg (C code, optional
hardware decode) hands over frames that are already the preview size, so painting one costs well under 1 ms.
If ffmpeg is missing or fails, the caller falls back to the QtMultimedia video path.
"""

from __future__ import annotations

import os
import shutil
import signal
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtGui import QImage


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def build_args(path: Path, start_sec: float, width: int, fps: int, hwdecode: bool) -> list[str]:
    height = max(2, int(round(width * 9 / 16 / 2)) * 2)
    args = ["-hide_banner", "-loglevel", "error", "-nostdin"]
    if hwdecode:
        args += ["-hwaccel", "auto"]
    if start_sec > 0.05:
        args += ["-ss", f"{start_sec:.3f}"]
    args += [
        "-re", "-i", str(path), "-an", "-sn",
        "-vf", f"fps={int(fps)},scale={width}:{height}:force_original_aspect_ratio=decrease:flags=fast_bilinear,"
               f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]
    return args


class FrameStream(QObject):
    frame_ready = Signal(QImage)
    failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._buf = bytearray()
        self._w = 0
        self._h = 0
        self._frame_bytes = 0
        self._path: Optional[Path] = None
        self._width = 640
        self._fps = 20
        self._hw = True
        self._start = 0.0
        self._got_frame = False
        self._retried = False
        self.frames = 0
        self._paused = False

    # ---- control ------------------------------------------------------
    def start(self, path: Path, start_sec: float = 0.0, *, width: int = 640, fps: int = 20, hwdecode: bool = True) -> bool:
        exe = shutil.which("ffmpeg")
        if not exe:
            return False
        self.stop()
        self._path, self._start = Path(path), float(start_sec)
        self._width, self._fps, self._hw = int(width), int(fps), bool(hwdecode)
        self._w = self._width
        self._h = max(2, int(round(self._width * 9 / 16 / 2)) * 2)
        self._frame_bytes = self._w * self._h * 3
        self._buf = bytearray()
        self._got_frame = False
        self._paused = False
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        proc.readyReadStandardOutput.connect(self._on_data)
        proc.finished.connect(self._on_finished)
        self._proc = proc
        proc.start(exe, build_args(self._path, self._start, self._w, self._fps, self._hw))
        return True

    def pause(self) -> None:
        if self._proc is not None and not self._paused and os.name == "posix":
            pid = int(self._proc.processId())
            if pid > 0:
                try:
                    os.kill(pid, signal.SIGSTOP)
                    self._paused = True
                except OSError:
                    pass

    def resume(self) -> None:
        if self._proc is not None and self._paused and os.name == "posix":
            try:
                os.kill(int(self._proc.processId()), signal.SIGCONT)
            except OSError:
                pass
            self._paused = False

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.readyReadStandardOutput.disconnect(self._on_data)
            proc.finished.disconnect(self._on_finished)
        except (RuntimeError, TypeError):
            pass
        if self._paused and os.name == "posix":
            try:
                os.kill(int(proc.processId()), signal.SIGCONT)
            except OSError:
                pass
        self._paused = False
        proc.kill()
        proc.waitForFinished(300)
        proc.deleteLater()

    def is_running(self) -> bool:
        return self._proc is not None

    # ---- data ---------------------------------------------------------
    def _on_data(self) -> None:
        proc = self._proc
        if proc is None:
            return
        self._buf += bytes(proc.readAllStandardOutput())
        fb = self._frame_bytes
        last: Optional[QImage] = None
        # Several frames may be waiting (UI was busy): show only the newest one.
        while len(self._buf) >= fb:
            chunk = bytes(self._buf[:fb])
            del self._buf[:fb]
            self.frames += 1
            self._got_frame = True
            last = QImage(chunk, self._w, self._h, self._w * 3, QImage.Format.Format_RGB888).copy()
        if last is not None:
            self.frame_ready.emit(last)

    def _on_finished(self, code: int, _status) -> None:
        proc = self._proc
        err = ""
        if proc is not None:
            err = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
        if not self._got_frame and code != 0:
            if self._hw and not self._retried and self._path is not None:
                self._retried = True  # hardware decode refused: try plain software decode once
                path, start, w, fps = self._path, self._start, self._width, self._fps
                QTimer.singleShot(0, lambda: self.start(path, start, width=w, fps=fps, hwdecode=False))
                return
            self.failed.emit(err or f"ffmpeg exited with code {code}")
        self._retried = False
        self._proc = None
