"""XDG MIME detection, desktop application associations, and terminal launching."""

from __future__ import annotations

import configparser
import logging
import mimetypes
import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from nookfm.core.rust_bridge import load_rust_core

logger = logging.getLogger(__name__)

# Initialize standard MIME types
mimetypes.init()

EXTRA_MIME_MAP = {
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".toml": "application/toml",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".rs": "text/x-rust",
    ".go": "text/x-go",
    ".ts": "text/typescript",
    ".tsx": "text/typescript",
    ".jsx": "text/javascript",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".7z": "application/x-7z-compressed",
    ".rar": "application/vnd.rar",
    ".xz": "application/x-xz",
    ".zst": "application/zstd",
}

TERMINAL_CANDIDATES = [
    ("xfce4-terminal", ["--working-directory"]),
    ("kitty", ["--directory"]),
    ("alacritty", ["--working-directory"]),
    ("foot", ["--working-directory"]),
    ("wezterm", ["start", "--cwd"]),
    ("konsole", ["--workdir"]),
    ("gnome-terminal", ["--working-directory"]),
    ("xterm", []),
]


@dataclass(frozen=True)
class DesktopApp:
    desktop_id: str
    name: str
    exec_cmd: str
    icon: str
    mime_types: tuple[str, ...]
    terminal: bool
    desktop_file: Path
    hidden: bool = False  # NoDisplay entries (imv, imv-dir, ...): not in menus, but fine for Open With

CUSTOM_PREFIX = "custom:"


def custom_app(command: str) -> "DesktopApp":
    """A program given as a plain command line, for example `imv-dir %f` or `mpv --fs`."""
    cmd = command.strip()
    return DesktopApp(
        desktop_id=CUSTOM_PREFIX + cmd,
        name=cmd,
        exec_cmd=cmd,
        icon="",
        mime_types=(),
        terminal=False,
        desktop_file=Path(""),
    )


def is_custom_app(app) -> bool:
    return str(getattr(app, "desktop_id", "")).startswith(CUSTOM_PREFIX)


def application_dirs() -> list[Path]:
    """Every folder that can hold .desktop files: user, system, XDG_DATA_DIRS, Flatpak and Snap exports."""
    dirs: list[Path] = []
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    dirs.append(data_home / "applications")
    for raw in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if raw.strip():
            dirs.append(Path(raw) / "applications")
    dirs += [
        Path("/usr/local/share/applications"),
        Path("/usr/share/applications"),
        Path.home() / ".local/share/flatpak/exports/share/applications",
        Path("/var/lib/flatpak/exports/share/applications"),
        Path("/var/lib/snapd/desktop/applications"),
    ]
    out: list[Path] = []
    for d in dirs:
        if d not in out:
            out.append(d)
    return out


class MimeService:
    """Handles MIME type resolution, .desktop discovery, file opening, and terminals."""

    def __init__(self) -> None:
        self._apps_cache: Optional[list[DesktopApp]] = None
        self._all_apps_cache: Optional[list[DesktopApp]] = None

    def detect_mime(self, path: Path, sniff_bytes: bool = True) -> str:
        rs = load_rust_core()
        if rs is not None:
            return str(rs.detect_mime(str(path), sniff_bytes=sniff_bytes))
        if path.is_symlink() and not path.exists():
            return "inode/symlink"
        if path.is_dir():
            return "inode/directory"
        ext = path.suffix.lower()
        if ext in EXTRA_MIME_MAP:
            return EXTRA_MIME_MAP[ext]
        name_lower = path.name.lower()
        if name_lower.endswith(".tar.gz"):
            return "application/x-compressed-tar"
        if name_lower.endswith(".tar.xz"):
            return "application/x-xz-compressed-tar"
        guess, _ = mimetypes.guess_type(name_lower, strict=False)
        if guess:
            return guess
        if not sniff_bytes:
            return "application/octet-stream"
        # Fast magic-bytes check for common files without extension (single-item inspection)
        try:
            with path.open("rb") as fh:
                head = fh.read(512)
            if head.startswith(b"%PDF-"):
                return "application/pdf"
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                return "image/png"
            if head.startswith(b"\xff\xd8\xff"):
                return "image/jpeg"
            if head.startswith((b"GIF87a", b"GIF89a")):
                return "image/gif"
            if head.startswith(b"PK\x03\x04"):
                return "application/zip"
            if b"\x00" not in head and head:
                return "text/plain"
        except OSError:
            pass
        return "application/octet-stream"

    def category_for_mime(self, mime: str, suffix: str = "") -> str:
        rs = load_rust_core()
        if rs is not None:
            return str(rs.category_for_mime(mime, suffix))
        if mime == "inode/directory":
            return "folder"
        if mime.startswith("image/"):
            return "image"
        if mime.startswith("video/"):
            return "video"
        if mime.startswith("audio/"):
            return "audio"
        if mime == "application/pdf":
            return "pdf"
        if mime in (
            "application/zip",
            "application/x-tar",
            "application/gzip",
            "application/x-compressed-tar",
            "application/x-xz-compressed-tar",
            "application/x-7z-compressed",
            "application/vnd.rar",
        ) or suffix.lower() in (".zip", ".tar", ".gz", ".tgz", ".xz", ".txz", ".7z", ".rar"):
            return "archive"
        if mime.startswith("text/") or suffix.lower() in (
            ".py", ".js", ".ts", ".tsx", ".json", ".toml", ".yaml", ".yml",
            ".sh", ".bash", ".zsh", ".c", ".cpp", ".h", ".rs", ".go", ".md", ".txt", ".conf", ".ini",
        ):
            return "text"
        return "file"

    def list_applications(self, refresh: bool = False) -> list[DesktopApp]:
        if self._apps_cache is not None and not refresh:
            return self._apps_cache
        search_dirs = application_dirs()
        rs = load_rust_core()
        if rs is not None:
            parsed = rs.parse_desktop_files([str(d) for d in search_dirs])
            self._apps_cache = [
                DesktopApp(
                    desktop_id=a.desktop_id,
                    name=a.name,
                    exec_cmd=a.exec_cmd,
                    icon=a.icon,
                    mime_types=tuple(a.mime_types),
                    terminal=bool(a.terminal),
                    desktop_file=Path(a.desktop_file),
                )
                for a in parsed
            ]
            return self._apps_cache
        seen: dict[str, DesktopApp] = {}
        for directory in search_dirs:
            if not directory.is_dir():
                continue
            try:
                files = sorted(directory.glob("*.desktop"))
            except OSError:
                continue
            for desktop_file in files:
                if desktop_file.name in seen:
                    continue
                app = self._parse_desktop_file(desktop_file)
                if app is not None:
                    seen[desktop_file.name] = app
        self._apps_cache = sorted(seen.values(), key=lambda a: a.name.lower())
        return self._apps_cache

    def list_all_applications(self) -> list[DesktopApp]:
        """Every program that has a .desktop entry, including hidden (NoDisplay) ones such as imv."""
        if self._all_apps_cache is not None:
            return self._all_apps_cache
        seen: dict[str, DesktopApp] = {a.desktop_id: a for a in self.list_applications()}
        for directory in application_dirs():
            if not directory.is_dir():
                continue
            try:
                files = sorted(directory.glob("*.desktop"))
            except OSError:
                continue
            for desktop_file in files:
                if desktop_file.name in seen:
                    continue
                app = self._parse_desktop_file(desktop_file, allow_hidden=True)
                if app is not None:
                    seen[desktop_file.name] = app
        self._all_apps_cache = sorted(seen.values(), key=lambda a: a.name.lower())
        return self._all_apps_cache

    def apps_for_mime(self, mime: str, include_hidden: bool = True) -> list[DesktopApp]:
        apps = self.list_all_applications() if include_hidden else self.list_applications()
        major = mime.split("/", 1)[0] + "/*" if "/" in mime else ""
        exact = [a for a in apps if mime in a.mime_types]
        wildcard = [a for a in apps if major and major in a.mime_types and a not in exact]
        return exact + wildcard

    def _parse_desktop_file(self, path: Path, allow_hidden: bool = False) -> Optional[DesktopApp]:
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(path, encoding="utf-8")
        except Exception:
            return None
        if "Desktop Entry" not in cp:
            return None
        entry = cp["Desktop Entry"]
        if entry.get("Type", "") != "Application":
            return None
        no_display = entry.get("NoDisplay", "false").lower() == "true"
        if no_display and not allow_hidden:
            return None
        if entry.get("Hidden", "false").lower() == "true":
            return None
        name = entry.get("Name", "").strip()
        exec_cmd = entry.get("Exec", "").strip()
        if not name or not exec_cmd:
            return None
        mimes = tuple(m.strip() for m in entry.get("MimeType", "").split(";") if m.strip())
        return DesktopApp(
            desktop_id=path.name,
            name=name,
            exec_cmd=exec_cmd,
            icon=entry.get("Icon", ""),
            mime_types=mimes,
            terminal=entry.get("Terminal", "false").lower() == "true",
            desktop_file=path,
            hidden=no_display,
        )

    def open_file(self, path: Path) -> bool:
        """Open file using gio open or xdg-open safely without shell interpolation."""
        for opener in ("gio", "xdg-open"):
            exe = shutil.which(opener)
            if not exe:
                continue
            args = [exe, "open", str(path)] if opener == "gio" else [exe, str(path)]
            try:
                subprocess.Popen(
                    args,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                continue
        return False

    def launch_app(self, app: DesktopApp, targets: list[Path]) -> bool:
        """Launch a specific .desktop application with target file paths."""
        gio = shutil.which("gio")
        if gio and len(targets) == 1 and not is_custom_app(app):
            try:
                subprocess.Popen(
                    [gio, "launch", str(app.desktop_file), str(targets[0])],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                pass

        try:
            tokens = shlex.split(app.exec_cmd)
        except ValueError:
            return False

        cmd: list[str] = []
        inserted = False
        file_strs = [str(p) for p in targets]
        for tok in tokens:
            if tok in ("%f", "%u"):
                if file_strs:
                    cmd.append(file_strs[0])
                inserted = True
            elif tok in ("%F", "%U"):
                cmd.extend(file_strs)
                inserted = True
            elif tok in ("%i", "%c", "%k"):
                continue
            else:
                cmd.append(tok)
        if not inserted:
            cmd.extend(file_strs)
        if not cmd:
            return False
        try:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            return False

    def detect_terminal(self, preferred: str = "auto") -> Optional[tuple[str, list[str]]]:
        if preferred and preferred != "auto":
            exe = shutil.which(preferred)
            if exe:
                for name, flags in TERMINAL_CANDIDATES:
                    if name == preferred:
                        return exe, flags
                return exe, []
        env_term = os.environ.get("TERMINAL", "").strip()
        if env_term and shutil.which(env_term):
            for name, flags in TERMINAL_CANDIDATES:
                if Path(env_term).name == name:
                    return shutil.which(env_term) or env_term, flags
            return shutil.which(env_term) or env_term, []
        for name, flags in TERMINAL_CANDIDATES:
            exe = shutil.which(name)
            if exe:
                return exe, flags
        return None

    def open_terminal(self, directory: Path, preferred: str = "auto", run_command: str | None = None) -> bool:
        """Open a terminal in ``directory``, optionally running a command in it."""
        term = self.detect_terminal(preferred)
        if not term:
            return False
        exe, flags = term
        args = [exe]
        if flags:
            args.extend(flags + [str(directory)])
        if run_command:
            # Keep the window open after the command so the output can be read.
            shell_cmd = f"cd {shlex.quote(str(directory))} && {run_command}; echo; echo '[nookfm] finished - press Enter to close'; read"
            args.extend(["-e", "bash", "-lc", shell_cmd])
        try:
            subprocess.Popen(
                args,
                cwd=str(directory),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            return False

    @staticmethod
    def expand_command_placeholders(
        command: str,
        working_dir: Path,
        selected_paths: Optional[list[Path]] = None,
    ) -> str:
        """Substitute {dir}, {file}, and {files} with shell-quoted paths."""
        paths = selected_paths or []
        first = shlex.quote(str(paths[0])) if paths else shlex.quote(str(working_dir))
        all_quoted = " ".join(shlex.quote(str(p)) for p in paths) if paths else first
        out = command.replace("{dir}", shlex.quote(str(working_dir)))
        out = out.replace("{files}", all_quoted)
        out = out.replace("{file}", first)
        return out

    def run_custom_command(
        self,
        command: str,
        working_dir: Path,
        selected_paths: Optional[list[Path]] = None,
        run_in_terminal: bool = False,
        preferred_terminal: str = "auto",
    ) -> bool:
        """Launch a user-defined custom sidebar shortcut command."""
        raw = command.strip()
        if not raw:
            return False
        cwd = working_dir if working_dir.is_dir() else Path.home()
        expanded = self.expand_command_placeholders(raw, cwd, selected_paths)

        if run_in_terminal:
            term = self.detect_terminal(preferred_terminal)
            if not term:
                return False
            exe, _flags = term
            term_name = Path(exe).name
            shell_cmd = f"{expanded}; echo; read -n 1 -s -r -p 'Press any key to close...'"
            if term_name == "wezterm":
                args = [exe, "start", "--cwd", str(cwd), "--", "/bin/sh", "-c", shell_cmd]
            elif term_name in ("kitty", "foot", "alacritty", "xfce4-terminal", "konsole", "gnome-terminal", "xterm"):
                exec_flag = "-x" if term_name in ("xfce4-terminal",) else ("--" if term_name == "gnome-terminal" else "-e")
                args = [exe, exec_flag, "/bin/sh", "-c", shell_cmd]
            else:
                args = [exe, "-e", "/bin/sh", "-c", shell_cmd]
            try:
                subprocess.Popen(
                    args,
                    cwd=str(cwd),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                return False

        needs_shell = any(tok in expanded for tok in ("|", "&&", "||", ";", ">", "<", "$(", "`", "~"))
        try:
            if needs_shell:
                argv = ["/bin/sh", "-c", expanded]
            else:
                argv = [os.path.expanduser(tok) for tok in shlex.split(expanded)]
            if not argv:
                return False
            subprocess.Popen(
                argv,
                cwd=str(cwd),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except (OSError, ValueError):
            return False
