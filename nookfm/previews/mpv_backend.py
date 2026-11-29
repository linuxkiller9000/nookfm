"""MPV backend integration (python-mpv / libmpv and native mpv JSON IPC socket) for side-view previews."""

from __future__ import annotations

import ctypes.util
import importlib.util
import json
import logging
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

_LIVE_PROCS: "set[subprocess.Popen]" = set()


def _die_with_parent() -> None:
    """Child-side hook: the kernel kills mpv if NookFM dies, even on a crash."""
    try:
        import signal

        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, int(signal.SIGKILL), 0, 0, 0)
    except Exception:
        pass


def kill_all_players() -> None:
    """Terminate every mpv child this process started. Safe to call twice."""
    for proc in list(_LIVE_PROCS):
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=0.5)
        except Exception:
            pass
        _LIVE_PROCS.discard(proc)


import atexit as _atexit

_atexit.register(kill_all_players)


@dataclass(frozen=True)
class MpvCapabilities:
    python_mpv: bool
    libmpv_path: Optional[str]
    mpv_binary: Optional[str]

    @property
    def has_mpv(self) -> bool:
        return self.python_mpv or bool(self.mpv_binary)

    @property
    def preferred_label(self) -> str:
        if self.python_mpv:
            return "libmpv (python-mpv)"
        if self.mpv_binary:
            return "mpv IPC"
        return "QtMultimedia fallback"


def detect_mpv_capabilities() -> MpvCapabilities:
    py_mpv = importlib.util.find_spec("mpv") is not None
    lib_path = ctypes.util.find_library("mpv")
    if not lib_path:
        for candidate in ("/usr/lib/libmpv.so.2", "/usr/lib/libmpv.so", "/usr/lib64/libmpv.so.2"):
            if Path(candidate).exists():
                lib_path = candidate
                break
    mpv_bin = shutil.which("mpv")
    return MpvCapabilities(
        python_mpv=py_mpv,
        libmpv_path=lib_path,
        mpv_binary=mpv_bin,
    )


def _is_x11_qt_platform() -> bool:
    """Return True when Qt is running on X11/XCB where --wid embedding works directly."""
    qpa = os.environ.get("QT_QPA_PLATFORM", "").lower()
    if qpa:
        return "xcb" in qpa or "x11" in qpa
    if os.environ.get("WAYLAND_DISPLAY"):
        return False
    return bool(os.environ.get("DISPLAY"))


class MpvIpcClient:
    """Low-overhead mpv subprocess + UNIX JSON IPC socket controller."""

    def __init__(
        self,
        mpv_bin: str,
        win_id: Optional[int] = None,
        on_position: Optional[Callable[[float, float], None]] = None,
        on_state: Optional[Callable[[bool], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._mpv_bin = mpv_bin
        self._win_id = win_id
        self._on_position = on_position
        self._on_state = on_state
        self._on_error = on_error

        self._proc: Optional[subprocess.Popen] = None
        self._sock: Optional[socket.socket] = None
        self._sock_dir: Optional[Path] = None
        self._sock_path: Optional[Path] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self._lock = threading.Lock()
        self._req_id = 1
        self._duration = 0.0
        self._position = 0.0
        self._has_video_mode = False

    def ensure_started(self, is_video: bool) -> bool:
        if self._proc is not None and self._proc.poll() is None and self._sock is not None:
            return True

        if is_video and not (self._win_id and _is_x11_qt_platform()):
            return False  # never let mpv open a window of its own next to the preview
        self.release()
        self._stop_flag.clear()
        self._has_video_mode = is_video
        sock_dir = Path(tempfile.mkdtemp(prefix="nookfm_mpv_"))
        sock_path = sock_dir / "ipc.sock"
        self._sock_dir = sock_dir
        self._sock_path = sock_path

        args = [
            self._mpv_bin,
            "--idle=yes",
            "--no-config",
            "--no-terminal",
            "--quiet",
            "--profile=fast",
            "--cache=no",
            "--demuxer-max-bytes=8M",
            "--demuxer-readahead-secs=2",
            "--keep-open=no",
            "--osd-level=0",
            "--ytdl=no",
            "--hwdec=auto-safe",
            f"--input-ipc-server={sock_path}",
        ]
        if is_video and self._win_id and _is_x11_qt_platform():
            args.extend([
                f"--wid={int(self._win_id)}",
                "--osc=no",
                "--input-default-bindings=no",
                "--input-vo-keyboard=no",
            ])
        elif not is_video:
            args.extend([
                "--vid=no",
                "--force-window=no",
                "--osc=no",
                "--input-default-bindings=no",
                "--input-vo-keyboard=no",
            ])
        else:
            args.extend(["--vid=no", "--force-window=no"])

        try:
            self._proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                preexec_fn=_die_with_parent if os.name == "posix" else None,
            )
            _LIVE_PROCS.add(self._proc)
        except Exception as exc:
            self.release()
            if self._on_error:
                self._on_error(f"Failed to launch mpv: {exc}")
            return False

        # Wait briefly (up to 1.5s) for mpv to bind its UNIX IPC socket
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                err = ""
                try:
                    err = (self._proc.stderr.read() or "").strip() if self._proc.stderr else ""
                except Exception:
                    pass
                self.release()
                if self._on_error:
                    self._on_error(err or "mpv exited before opening IPC socket")
                return False
            if sock_path.exists():
                try:
                    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    sock.connect(str(sock_path))
                    sock.settimeout(0.5)
                    self._sock = sock
                    break
                except OSError:
                    pass
            time.sleep(0.025)

        if self._sock is None:
            self.release()
            if self._on_error:
                self._on_error("Timed out connecting to mpv IPC socket")
            return False

        self._reader_thread = threading.Thread(target=self._read_loop, name="nookfm-mpv-ipc", daemon=True)
        self._reader_thread.start()

        # Subscribe to property updates (event-driven, zero polling timers)
        self._send_cmd("observe_property", 1, "time-pos")
        self._send_cmd("observe_property", 2, "duration")
        self._send_cmd("observe_property", 3, "pause")
        self._send_cmd("observe_property", 4, "eof-reached")
        return True

    def _send_cmd(self, *command: Any) -> None:
        with self._lock:
            if self._sock is None:
                return
            self._req_id += 1
            payload = json.dumps({"command": list(command), "request_id": self._req_id}) + "\n"
            try:
                self._sock.sendall(payload.encode("utf-8"))
            except OSError:
                pass

    def _read_loop(self) -> None:
        buf = b""
        while not self._stop_flag.is_set() and self._sock is not None:
            try:
                chunk = self._sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8", errors="replace"))
                    except json.JSONDecodeError:
                        continue
                    self._handle_ipc_message(msg)
            except socket.timeout:
                continue
            except OSError:
                break

    def _handle_ipc_message(self, msg: dict[str, Any]) -> None:
        if msg.get("event") != "property-change":
            return
        name = msg.get("name")
        data = msg.get("data")
        if name == "time-pos" and isinstance(data, (int, float)):
            self._position = max(0.0, float(data))
            if self._on_position:
                self._on_position(self._position, self._duration)
        elif name == "duration" and isinstance(data, (int, float)):
            self._duration = max(0.0, float(data))
            if self._on_position:
                self._on_position(self._position, self._duration)
        elif name == "pause" and isinstance(data, bool):
            if self._on_state:
                self._on_state(not data)
        elif name == "eof-reached" and data is True:
            if self._on_state:
                self._on_state(False)

    def load_file(self, path: Path, is_video: bool, start_paused: bool = True) -> bool:
        if is_video != self._has_video_mode or self._proc is None or self._proc.poll() is not None:
            if not self.ensure_started(is_video):
                return False
        self._position = 0.0
        self._duration = 0.0
        self._send_cmd("set_property", "pause", bool(start_paused))
        self._send_cmd("loadfile", str(path), "replace")
        return True

    def set_paused(self, paused: bool) -> None:
        self._send_cmd("set_property", "pause", bool(paused))

    def stop(self) -> None:
        self._send_cmd("set_property", "pause", True)
        self._send_cmd("seek", 0, "absolute")
        self._position = 0.0
        if self._on_position:
            self._on_position(0.0, self._duration)
        if self._on_state:
            self._on_state(False)

    def seek_seconds(self, pos_s: float) -> None:
        self._send_cmd("seek", max(0.0, float(pos_s)), "absolute")

    def set_volume(self, volume_pct: int) -> None:
        self._send_cmd("set_property", "volume", max(0, min(150, int(volume_pct))))

    def set_muted(self, muted: bool) -> None:
        self._send_cmd("set_property", "mute", bool(muted))

    def set_speed(self, speed: float) -> None:
        self._send_cmd("set_property", "speed", max(0.25, min(4.0, float(speed))))

    def command(self, *args: Any) -> Any:
        """Send a raw mpv command (used for subtitles, loop and other properties)."""
        if self._sock is None:
            return None
        self._send_cmd(*args)
        return True

    def release(self) -> None:
        self._stop_flag.set()
        if self._sock is not None:
            try:
                self._send_cmd("quit")
            except Exception:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        proc = self._proc
        self._proc = None
        sock_path = self._sock_path
        sock_dir = self._sock_dir
        self._sock_path = None
        self._sock_dir = None

        if proc is not None:
            def _reap() -> None:
                try:
                    proc.wait(timeout=0.3)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=0.3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                _LIVE_PROCS.discard(proc)
                if proc.stderr is not None:
                    try:
                        proc.stderr.close()
                    except OSError:
                        pass
                if sock_path and sock_path.exists():
                    try:
                        sock_path.unlink()
                    except OSError:
                        pass
                if sock_dir and sock_dir.exists():
                    try:
                        sock_dir.rmdir()
                    except OSError:
                        pass

            threading.Thread(target=_reap, name="nookfm-mpv-reap", daemon=True).start()
        else:
            if sock_path and sock_path.exists():
                try:
                    sock_path.unlink()
                except OSError:
                    pass
            if sock_dir and sock_dir.exists():
                try:
                    sock_dir.rmdir()
                except OSError:
                    pass


class LibMpvClient:
    """Direct libmpv backend via python-mpv with wid embedding."""

    def __init__(
        self,
        win_id: Optional[int] = None,
        on_position: Optional[Callable[[float, float], None]] = None,
        on_state: Optional[Callable[[bool], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._win_id = win_id
        self._on_position = on_position
        self._on_state = on_state
        self._on_error = on_error
        self._player: Any = None
        self._position = 0.0
        self._duration = 0.0

    def ensure_started(self, is_video: bool) -> bool:
        if self._player is not None:
            return True
        if is_video and not (self._win_id and _is_x11_qt_platform()):
            return False
        try:
            import mpv  # type: ignore[import-not-found]

            kwargs: dict[str, Any] = {
                "vo": "gpu",
                "hwdec": "auto-safe",
                "keep_open": "yes",
                "pause": True,
                "idle": "yes",
                "osc": False,
                "input_default_bindings": False,
                "input_vo_keyboard": False,
                "ytdl": False,
            }
            if is_video and self._win_id and _is_x11_qt_platform():
                kwargs["wid"] = str(int(self._win_id))
            player = mpv.MPV(**kwargs)

            @player.property_observer("time-pos")
            def _on_time(_name, val) -> None:
                if isinstance(val, (int, float)):
                    self._position = max(0.0, float(val))
                    if self._on_position:
                        self._on_position(self._position, self._duration)

            @player.property_observer("duration")
            def _on_dur(_name, val) -> None:
                if isinstance(val, (int, float)):
                    self._duration = max(0.0, float(val))
                    if self._on_position:
                        self._on_position(self._position, self._duration)

            @player.property_observer("pause")
            def _on_pause(_name, val) -> None:
                if isinstance(val, bool) and self._on_state:
                    self._on_state(not val)

            self._player = player
            return True
        except Exception as exc:
            if self._on_error:
                self._on_error(f"libmpv init failed: {exc}")
            return False

    def load_file(self, path: Path, is_video: bool, start_paused: bool = True) -> bool:
        if not self.ensure_started(is_video):
            return False
        self._position = 0.0
        self._duration = 0.0
        self._player.pause = bool(start_paused)
        self._player.vid = "auto" if is_video else False
        self._player.play(str(path))
        return True

    def set_paused(self, paused: bool) -> None:
        if self._player is not None:
            self._player.pause = bool(paused)

    def stop(self) -> None:
        if self._player is not None:
            self._player.pause = True
            self._player.seek(0, reference="absolute")
        self._position = 0.0
        if self._on_position:
            self._on_position(0.0, self._duration)
        if self._on_state:
            self._on_state(False)

    def seek_seconds(self, pos_s: float) -> None:
        if self._player is not None:
            self._player.seek(max(0.0, float(pos_s)), reference="absolute")

    def set_volume(self, volume_pct: int) -> None:
        if self._player is not None:
            self._player.volume = max(0, min(150, int(volume_pct)))

    def set_muted(self, muted: bool) -> None:
        if self._player is not None:
            self._player.mute = bool(muted)

    def set_speed(self, speed: float) -> None:
        if self._player is not None:
            self._player.speed = max(0.25, min(4.0, float(speed)))

    def command(self, *args: Any) -> Any:
        """Send a raw mpv command through python-mpv (subtitles, loop and friends)."""
        if self._player is None:
            return None
        try:
            return self._player.command(*args)
        except Exception:
            return None

    def release(self) -> None:
        if self._player is not None:
            try:
                self._player.terminate()
            except Exception:
                pass
            self._player = None
