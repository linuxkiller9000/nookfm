"""Decide how a file should open, the way Thunar and Dolphin do.

The desktop's own opener (``gio open`` / ``xdg-open``) handles ordinary files
well, but it is the wrong answer for the things people actually double-click in
a file manager: a shell script, an AppImage that lost its execute bit, a
``.desktop`` launcher, or a file type nothing is registered for. This module
classifies those cases so the window can ask the right question instead of
silently doing nothing.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Extensions that are scripts or programs by nature, even when the execute bit
# is missing or the file has no shebang the desktop would recognise.
SCRIPT_SUFFIXES = frozenset(
    {".sh", ".bash", ".zsh", ".fish", ".ksh", ".csh", ".py", ".pl", ".rb", ".lua", ".php", ".run", ".command"}
)
EXECUTABLE_SUFFIXES = frozenset({".appimage", ".exe", ".bin"})
TERMINAL_SCRIPT_SUFFIXES = frozenset({".sh", ".bash", ".zsh", ".fish", ".ksh", ".csh", ".run", ".command"})


@dataclass
class OpenPlan:
    """What the window should do with a path."""

    kind: str  # directory | executable | appimage | desktop_entry | document | missing
    needs_exec_bit: bool = False
    wants_terminal: bool = False
    reason: str = ""
    detail: str = ""

    @property
    def asks_user(self) -> bool:
        """True when opening this needs a decision rather than a plain hand-off."""
        return self.kind in ("executable", "appimage", "desktop_entry") or self.needs_exec_bit


def has_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(2) == b"#!"
    except OSError:
        return False


def is_executable(path: Path) -> bool:
    try:
        return path.is_file() and bool(path.stat().st_mode & stat.S_IXUSR)
    except OSError:
        return False


def make_executable(path: Path) -> bool:
    """chmod +x for the owner, group and others, keeping existing bits."""
    try:
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return True
    except OSError:
        return False


def classify(path: Path) -> OpenPlan:
    """Work out how this path wants to be opened."""
    path = Path(path)
    if not path.exists():
        return OpenPlan("missing", reason="The file no longer exists.")
    if path.is_dir():
        return OpenPlan("directory")

    name = path.name.lower()
    suffix = path.suffix.lower()
    executable = is_executable(path)

    if suffix == ".desktop":
        return OpenPlan("desktop_entry", detail=str(path))

    if suffix in EXECUTABLE_SUFFIXES or name.endswith(".appimage"):
        if not executable:
            return OpenPlan(
                "appimage",
                needs_exec_bit=True,
                reason="This program is not marked as executable, so it cannot start yet.",
            )
        return OpenPlan("appimage", wants_terminal=False, reason="This is a program.")

    looks_script = suffix in SCRIPT_SUFFIXES or (executable and has_shebang(path))
    if looks_script:
        if not executable:
            return OpenPlan(
                "executable",
                needs_exec_bit=True,
                wants_terminal=suffix in TERMINAL_SCRIPT_SUFFIXES,
                reason="This is a script that is not marked as executable.",
            )
        return OpenPlan(
            "executable",
            wants_terminal=suffix in TERMINAL_SCRIPT_SUFFIXES,
            reason="This is a script. Running it executes code.",
        )

    if executable and suffix not in (".txt", ".md", ".pdf"):
        return OpenPlan("executable", reason="This file is executable.")

    return OpenPlan("document")


def read_desktop_entry(path: Path) -> Optional[dict[str, str]]:
    """Minimal .desktop parse: Name, Exec, Terminal, Icon, Type."""
    import configparser

    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str  # type: ignore[assignment]
    try:
        cp.read(path, encoding="utf-8")
    except Exception:
        return None
    if "Desktop Entry" not in cp:
        return None
    entry = cp["Desktop Entry"]
    if entry.get("Type", "Application") != "Application":
        return None
    return {
        "name": entry.get("Name", path.stem).strip() or path.stem,
        "exec": entry.get("Exec", "").strip(),
        "terminal": entry.get("Terminal", "false").strip().lower() == "true",
        "icon": entry.get("Icon", "").strip(),
        "type": entry.get("Type", "Application"),
    }


def desktop_exec_argv(exec_line: str, targets: Optional[list[Path]] = None) -> list[str]:
    """Turn a desktop Exec line into an argv, dropping field codes."""
    if not exec_line:
        return []
    parts = [p for p in exec_line.split() if not (p.startswith("%") and len(p) == 2)]
    argv = [p for p in parts if not p.startswith("%")]
    if targets:
        if any("%F" in p or "%U" in p or "%f" in p or "%u" in p for p in exec_line.split()):
            pass
        argv.extend(str(t) for t in targets)
    return argv


def launch_desktop_entry(path: Path, targets: Optional[list[Path]] = None) -> bool:
    """Start a .desktop launcher, preferring gio so its own startup handling runs."""
    gio = shutil.which("gio")
    if gio:
        try:
            subprocess.Popen(
                [gio, "launch", str(path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            pass
    info = read_desktop_entry(path)
    if not info:
        return False
    argv = desktop_exec_argv(info.get("exec", ""), targets)
    if not argv:
        return False
    try:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def run_program(path: Path, *, in_terminal: bool = False, preferred_terminal: str = "auto") -> bool:
    """Run a program or script, optionally inside a terminal emulator."""
    path = Path(path)
    if not is_executable(path):
        return False
    if in_terminal:
        from nookfm.filesystem.mime import MimeService

        return MimeService().open_terminal(path.parent, preferred=preferred_terminal, run_command=f"./{path.name}")
    try:
        subprocess.Popen(
            [str(path)],
            cwd=str(path.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def default_app_name(path: Path) -> str:
    """Best-effort name of the registered handler for this file, or ''."""
    gio = shutil.which("gio")
    if not gio:
        return ""
    try:
        from nookfm.filesystem.mime import MimeService

        mime = MimeService().guess_mime(path)
        proc = subprocess.run([gio, "mime", str(mime)], capture_output=True, text=True, timeout=5)
        for line in proc.stdout.splitlines():
            if line.lower().startswith("default application:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        return ""
    return ""


# Policies for opening programs and scripts: "ask", "run", "run_in_terminal", "display".
EXEC_POLICIES = ("ask", "run", "run_in_terminal", "display")


def resolve_action(plan: OpenPlan, policy: str = "ask") -> str:
    """Decide what to do without asking, or return "ask" when a person should choose.

    ``policy`` is the opening.executables setting. A file that still needs its
    execute bit always asks, because granting it is a change to the file.
    """
    if plan.kind == "directory":
        return "navigate"
    if plan.kind == "missing":
        return "error"
    if plan.kind == "document":
        return "open"
    if plan.needs_exec_bit:
        return "ask"
    if policy not in EXEC_POLICIES:
        policy = "ask"
    if policy != "ask":
        return policy
    return "ask"


def default_terminal_action(plan: OpenPlan) -> str:
    """The action the dialog should preselect for this plan."""
    if plan.wants_terminal:
        return "run_in_terminal"
    return "run"
