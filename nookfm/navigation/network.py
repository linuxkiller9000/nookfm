"""Server connections (SFTP and SMB) that open as ordinary folders.

Nothing here invents a protocol: SFTP goes through sshfs, which uses the ssh
keys already on the machine, and SMB goes through gio, which is part of GLib.
When neither is installed the message says what to install instead of failing
silently.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

MOUNT_TIMEOUT_SECONDS = 25.0


@dataclass(frozen=True)
class NetworkLocation:
    kind: str  # "sftp" or "smb"
    host: str
    user: str = ""
    port: int = 0
    path: str = ""  # remote directory for sftp, share name for smb
    label: str = ""

    @property
    def uri(self) -> str:
        return to_uri(self)

    @property
    def display(self) -> str:
        if self.label:
            return self.label
        head = f"{self.user}@{self.host}" if self.user else self.host
        return f"{head}:{self.path}" if self.path else head

    @property
    def slug(self) -> str:
        raw = f"{self.kind}-{self.user or 'guest'}-{self.host}-{self.path or 'root'}"
        return re.sub(r"[^a-zA-Z0-9._-]+", "-", raw).strip("-").lower()

    def key(self) -> str:
        return self.uri


@dataclass(frozen=True)
class NetworkResult:
    ok: bool
    message: str = ""
    mount_path: Optional[Path] = None


def to_uri(loc: NetworkLocation) -> str:
    kind = (loc.kind or "sftp").lower()
    user = f"{loc.user}@" if loc.user else ""
    port = f":{loc.port}" if loc.port and kind == "sftp" else ""
    path = loc.path.strip("/")
    if kind == "smb":
        return f"smb://{user}{loc.host}/{path}".rstrip("/")
    return f"sftp://{user}{loc.host}{port}/{path}".rstrip("/")


def parse_uri(uri: str) -> Optional[NetworkLocation]:
    """Read sftp://user@host:22/path and smb://user@host/share, or a bare host."""
    text = (uri or "").strip()
    if not text:
        return None
    kind = "sftp"
    if text.startswith("smb://"):
        kind, text = "smb", text[len("smb://"):]
    elif text.startswith("sftp://"):
        text = text[len("sftp://"):]
    elif text.startswith("ssh://"):
        text = text[len("ssh://"):]
    user = ""
    if "@" in text.split("/")[0]:
        user, text = text.split("@", 1)
    head, _, path = text.partition("/")
    port = 0
    if ":" in head and kind == "sftp":
        head, port_text = head.split(":", 1)
        port = int(port_text) if port_text.isdigit() else 0
    if not head:
        return None
    return NetworkLocation(kind=kind, host=head, user=user, port=port, path=path.strip("/"))


def mount_root(config: Any) -> Path:
    configured = str(config.get("network.mount_root", "") or "").strip()
    if configured:
        return Path(configured).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "nookfm" / "mounts"


def mount_point(loc: NetworkLocation, root: Path) -> Path:
    return Path(root) / loc.slug


def is_mounted(loc: NetworkLocation, root: Path) -> bool:
    point = mount_point(loc, root)
    try:
        return point.exists() and os.path.ismount(point)
    except OSError:
        return False


def sshfs_available() -> bool:
    return shutil.which("sshfs") is not None


def gio_available() -> bool:
    return shutil.which("gio") is not None


def mount_command(loc: NetworkLocation, point: Path, *, config: Any = None) -> list[str]:
    """The exact argv used to mount this location, so it can be shown and tested."""
    if loc.kind == "smb":
        return ["gio", "mount", loc.uri]
    remote = f"{loc.user + '@' if loc.user else ''}{loc.host}:{loc.path or '/'}"
    argv = [shutil.which("sshfs") or "sshfs", remote, str(point)]
    if loc.port:
        argv.extend(["-p", str(loc.port)])
    options = ["BatchMode=yes", "StrictHostKeyChecking=accept-new", "reconnect", "ServerAliveInterval=15"]
    extra = str((config.get("network.sshfs_options", "") if config is not None else "") or "").strip()
    if extra:
        options.extend(part for part in extra.split(",") if part.strip())
    argv.extend(["-o", ",".join(options)])
    return argv


def _run(argv: list[str]) -> NetworkResult:
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=MOUNT_TIMEOUT_SECONDS,
            check=False,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return NetworkResult(False, f"Could not run {argv[0]}: {exc}")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return NetworkResult(False, detail[0] if detail else f"{argv[0]} failed")
    return NetworkResult(True)


def mount(loc: NetworkLocation, root: Path, *, config: Any = None) -> NetworkResult:
    """Mount a location and return the folder to open."""
    point = mount_point(loc, root)
    if is_mounted(loc, root):
        return NetworkResult(True, "Already connected", point)
    if loc.kind == "smb" and not gio_available():
        return NetworkResult(False, "gio is not installed, so SMB shares cannot be opened")
    if loc.kind != "smb" and not sshfs_available():
        return NetworkResult(False, "sshfs is not installed; install sshfs to open SFTP servers")
    try:
        point.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return NetworkResult(False, f"Could not create {point}: {exc}")
    if loc.kind == "smb":
        result = _run(mount_command(loc, point, config=config))
        if not result.ok:
            return NetworkResult(False, result.message)
        gvfs = Path.home() / ".gvfs"
        candidates = sorted(gvfs.glob(f"{loc.kind}:host={loc.host}*")) if gvfs.is_dir() else []
        target = candidates[0] if candidates else point
        return NetworkResult(True, f"Connected to {loc.display}", target)
    result = _run(mount_command(loc, point, config=config))
    if not result.ok:
        return NetworkResult(False, result.message)
    return NetworkResult(True, f"Connected to {loc.display}", point)


def unmount(loc: NetworkLocation, root: Path) -> NetworkResult:
    point = mount_point(loc, root)
    if not is_mounted(loc, root):
        return NetworkResult(True, "Not connected")
    for argv in (["fusermount3", "-u", str(point)], ["fusermount", "-u", str(point)], ["umount", str(point)]):
        if not shutil.which(argv[0]):
            continue
        result = _run(argv)
        if result.ok:
            return NetworkResult(True, f"Disconnected {loc.display}")
    return NetworkResult(False, f"Could not disconnect {point}")


def saved_locations(config: Any) -> list[NetworkLocation]:
    raw = config.get("network.locations", []) or []
    out: list[NetworkLocation] = []
    for item in raw:
        if isinstance(item, dict):
            try:
                out.append(
                    NetworkLocation(
                        kind=str(item.get("kind", "sftp")),
                        host=str(item.get("host", "")),
                        user=str(item.get("user", "")),
                        port=int(item.get("port", 0) or 0),
                        path=str(item.get("path", "")),
                        label=str(item.get("label", "")),
                    )
                )
            except (TypeError, ValueError):
                continue
        elif isinstance(item, str):
            loc = parse_uri(item)
            if loc is not None:
                out.append(loc)
    return [loc for loc in out if loc.host]


def save_location(config: Any, loc: NetworkLocation) -> None:
    items = [item for item in (config.get("network.locations", []) or []) if isinstance(item, dict)]
    items = [item for item in items if str(item.get("host", "")) != loc.host or str(item.get("path", "")) != loc.path
             or str(item.get("user", "")) != loc.user]
    items.append(
        {
            "kind": loc.kind,
            "host": loc.host,
            "user": loc.user,
            "port": loc.port,
            "path": loc.path,
            "label": loc.label,
        }
    )
    config.set("network.locations", items)


def forget_location(config: Any, loc: NetworkLocation) -> None:
    items = [
        item
        for item in (config.get("network.locations", []) or [])
        if not (
            isinstance(item, dict)
            and str(item.get("host", "")) == loc.host
            and str(item.get("path", "")) == loc.path
            and str(item.get("user", "")) == loc.user
        )
    ]
    config.set("network.locations", items)
