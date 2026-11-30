"""An embedded terminal panel: a shell inside the window, in the folder you are browsing.

The output goes through a small ANSI reader that keeps the text and drops the
control codes, so `ls --color`, `git status` and friends read normally instead of
filling the panel with escape junk.
"""

from __future__ import annotations

import os
import re
import select

try:
    import pty
except ImportError:  # Windows has no pseudo-terminals
    pty = None  # type: ignore[assignment]
import signal
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QFont, QKeySequence, QTextCursor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from nookfm.core.application import NookCoreApp

CSI_PATTERN = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
OSC_PATTERN = re.compile(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)")
SGR_PATTERN = re.compile(r"\x1b\[([0-9;]*)m")


@dataclass
class AnsiScreen:
    """Collects shell output into plain lines, honouring the control codes that matter."""

    lines: list[str] = field(default_factory=list)
    current: str = ""
    max_lines: int = 4000

    def feed(self, chunk: str) -> None:
        if not chunk:
            return
        text = OSC_PATTERN.sub("", chunk)
        index = 0
        while index < len(text):
            char = text[index]
            if char == "\x1b":
                match = CSI_PATTERN.match(text, index)
                if match:
                    self._apply_csi(match.group(0))
                    index = match.end()
                    continue
                # A bare escape or an unfinished sequence: skip just that byte.
                index += 1
                continue
            if char == "\r":
                # A PTY turns every newline into CRLF; only a lone CR rewrites the line.
                if index + 1 < len(text) and text[index + 1] == "\n":
                    self.lines.append(self.current)
                    self.current = ""
                    index += 2
                    continue
                self.current = ""
            elif char == "\n":
                self.lines.append(self.current)
                self.current = ""
            elif char == "\b":
                self.current = self.current[:-1]
            elif char == "\t":
                self.current += "    "
            elif char == "\x07":
                pass
            elif char >= " ":
                self.current += char
            index += 1
        if len(self.lines) > self.max_lines:
            self.lines = self.lines[-self.max_lines :]

    def _apply_csi(self, sequence: str) -> None:
        body = sequence[2:-1]
        final = sequence[-1]
        if final == "m":
            return  # colours are dropped on purpose
        if final == "K":
            self.current = ""
            return
        if final == "J":
            if body in ("2", "3"):
                self.lines.clear()
                self.current = ""
            else:
                self.current = ""
            return
        if final == "A" or final == "F":
            if self.lines:
                self.current = self.lines.pop()
            return
        if final == "D":
            self.current = self.current[:-1] if self.current else ""
            return
        if final == "G":
            self.current = ""
            return

    def text(self) -> str:
        body = "\n".join(self.lines)
        if self.current:
            body = f"{body}\n{self.current}" if body else self.current
        return body

    def clear(self) -> None:
        self.lines.clear()
        self.current = ""


def strip_ansi(text: str) -> str:
    return CSI_PATTERN.sub("", OSC_PATTERN.sub("", text))


def build_shell_argv(shell: Optional[str] = None) -> list[str]:
    """The shell to run: the user's $SHELL, else bash, else sh."""
    candidate = shell or os.environ.get("SHELL") or ""
    for path in (candidate, "/bin/bash", "/bin/sh"):
        if path and Path(path).exists():
            return [path, "-i"]
    return ["sh", "-i"]


class ShellSession:
    """A long-lived shell on a PTY, so `cd` sticks between commands."""

    def __init__(self, cwd: Path, shell: Optional[str] = None) -> None:
        self._master: Optional[int] = None
        self._proc: Optional[subprocess.Popen] = None
        self._reader: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._buffer: list[str] = []
        self._lock = threading.Lock()
        self._cwd = cwd
        self._shell = shell

    def start(self) -> bool:
        if self._master is not None:
            return True
        if pty is None:
            return False
        try:
            master, slave = pty.openpty()
        except (AttributeError, OSError):
            return False
        env = dict(os.environ)
        env["TERM"] = "dumb"
        env["PWD"] = str(self._cwd)
        try:
            self._proc = subprocess.Popen(
                build_shell_argv(self._shell),
                stdin=slave,
                stdout=slave,
                stderr=slave,
                cwd=str(self._cwd),
                env=env,
                start_new_session=True,
                close_fds=True,
            )
        except OSError:
            os.close(master)
            os.close(slave)
            return False
        os.close(slave)
        self._master = master
        self._stop.clear()
        self._reader = threading.Thread(target=self._read_loop, name="nookfm-shell", daemon=True)
        self._reader.start()
        return True

    def _read_loop(self) -> None:
        while not self._stop.is_set():
            master = self._master
            if master is None:
                break
            try:
                ready, _, _ = select.select([master], [], [], 0.2)
            except (OSError, ValueError):
                break
            if not ready:
                continue
            try:
                chunk = os.read(master, 8192)
            except (OSError, TypeError):
                break
            if not chunk:
                break
            with self._lock:
                self._buffer.append(chunk.decode("utf-8", errors="replace"))

    def take_output(self) -> str:
        with self._lock:
            text = "".join(self._buffer)
            self._buffer.clear()
        return text

    def send(self, text: str) -> None:
        if self._master is None:
            return
        try:
            os.write(self._master, text.encode("utf-8", errors="replace"))
        except OSError:
            pass

    def send_line(self, command: str) -> None:
        self.send(command + "\n")

    def interrupt(self) -> None:
        if self._master is None:
            return
        try:
            os.write(self._master, b"\x03")
        except OSError:
            pass

    def stop(self) -> None:
        self._stop.set()
        if self._master is not None:
            try:
                os.close(self._master)
            except OSError:
                pass
            self._master = None
        if self._proc is not None:
            try:
                self._proc.send_signal(signal.SIGTERM)
            except OSError:
                pass
            self._proc = None

    def is_running(self) -> bool:
        return self._master is not None


class TerminalPanel(QFrame):
    """Header, output area and one input line, backed by ShellSession."""

    closed = Signal()

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self._session: Optional[ShellSession] = None
        self._screen = AnsiScreen()
        self._cwd = Path.home()
        self.setObjectName("TerminalPanel")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(6)

        head = QHBoxLayout()
        title = QLabel("Terminal")
        title.setObjectName("MusicBarTitle")
        self.path_lbl = QLabel("")
        self.path_lbl.setObjectName("MutedLabel")
        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("MutedLabel")
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self.clear_output)
        self.interrupt_btn = QPushButton("Ctrl+C")
        self.interrupt_btn.clicked.connect(self.interrupt)
        self.close_btn = QPushButton("×")
        self.close_btn.setFixedWidth(28)
        self.close_btn.clicked.connect(self.close_panel)
        head.addWidget(title)
        head.addWidget(self.path_lbl, 1)
        head.addWidget(self.status_lbl)
        head.addWidget(self.clear_btn)
        head.addWidget(self.interrupt_btn)
        head.addWidget(self.close_btn)
        lay.addLayout(head)

        self.output = QPlainTextEdit()
        self.output.setObjectName("TerminalOutput")
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(4000)
        self.output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        lay.addWidget(self.output, 1)

        self.input = QLineEdit()
        self.input.setObjectName("TerminalInput")
        self.input.setPlaceholderText("Type a command and press Enter · cd works and sticks")
        self.input.returnPressed.connect(self._submit)
        self.input.installEventFilter(self)
        lay.addWidget(self.input)

        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._drain)

        self.apply_settings()

    def apply_look(self, config) -> None:
        """Take the panel's look from the registry and match the theme palette."""
        from nookfm.design.parts import atlas_qss_for, part_style, set_style_if_changed

        if part_style(config, "terminal") == "atlas":
            set_style_if_changed(self, atlas_qss_for(config, "terminal"))
        else:
            set_style_if_changed(self, "")
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    # ---- settings --------------------------------------------------
    def apply_settings(self) -> None:
        font_family = str(self._core.config.get("terminal.font_family", "") or "")
        size = int(self._core.config.get("terminal.font_size", 10) or 10)
        font = QFont(font_family) if font_family else QFont("Monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(max(7, min(20, size)))
        self.output.setFont(font)
        self.input.setFont(font)
        self.setMinimumHeight(int(self._core.config.get("terminal.height", 220) or 220))

    # ---- lifecycle -------------------------------------------------
    def open_in(self, directory: Path) -> None:
        self._cwd = Path(directory)
        self.path_lbl.setText(str(self._cwd))
        if self._session is None or not self._session.is_running():
            self._session = ShellSession(self._cwd, str(self._core.config.get("terminal.shell", "") or "") or None)
            if not self._session.start():
                self.status_lbl.setText("Could not start a shell here")
                return
            self._session.send_line("cd " + _quote(self._cwd))
            self.status_lbl.setText("shell running")
            self._timer.start()
        else:
            self._session.send_line("cd " + _quote(self._cwd))
        self.input.setFocus()

    def close_panel(self) -> None:
        self._timer.stop()
        if self._session is not None:
            self._session.stop()
            self._session = None
        self.hide()
        self.closed.emit()

    def shutdown(self) -> None:
        self._timer.stop()
        if self._session is not None:
            self._session.stop()
            self._session = None

    # ---- running ---------------------------------------------------
    def _submit(self) -> None:
        command = self.input.text()
        self.input.clear()
        if self._session is None or not self._session.is_running():
            self.open_in(self._cwd)
        if self._session is None:
            return
        self._session.send_line(command)

    def _drain(self) -> None:
        if self._session is None:
            return
        chunk = self._session.take_output()
        if not chunk:
            return
        self._screen.feed(chunk)
        text = self._screen.text()
        self.output.setPlainText(text)
        cursor = self.output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.output.setTextCursor(cursor)

    def clear_output(self) -> None:
        self._screen.clear()
        self.output.clear()

    def interrupt(self) -> None:
        if self._session is not None:
            self._session.interrupt()
            self.output.appendPlainText("^C")

    def current_text(self) -> str:
        return self.output.toPlainText()

    def shell_running(self) -> bool:
        return self._session is not None and self._session.is_running()


    def cleanup(self) -> None:
        self.shutdown()


def _quote(path: Path) -> str:
    text = str(path)
    if not text:
        return "."
    return "'" + text.replace("'", "'\\''") + "'"


def terminal_shortcut(core: NookCoreApp) -> str:
    from nookfm.core.config import DEFAULT_SHORTCUTS

    configured = dict(core.config.get("shortcuts", {}) or {})
    return str(configured.get("toggle_terminal", DEFAULT_SHORTCUTS.get("toggle_terminal", "Ctrl+`")) or "Ctrl+`")
