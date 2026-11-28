"""User-defined commands that run on the current selection, the way Thunar's custom actions do."""

from __future__ import annotations

import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

CONFIG_KEY = "actions.custom"

TARGETS = ("any", "files", "folders", "both")
TARGET_LABELS = {
    "any": "Files and folders",
    "files": "Files only",
    "folders": "Folders only",
    "both": "Files and folders mixed selection",
}
PLACEHOLDERS = "%f one file, %F all files, %u one file:// URI, %U all URIs, %d current folder, %D selected folders, %n first name"


@dataclass
class CustomAction:
    name: str
    command: str
    extensions: list[str] = field(default_factory=list)
    multiple: bool = True
    target: str = "any"
    run_in_terminal: bool = False
    confirm: bool = False
    working_dir: str = ""  # empty means the folder being browsed

    # ---- matching -------------------------------------------------
    def matches(self, path: Path) -> bool:
        if not self.extensions:
            return True
        suffix = path.suffix.lower().lstrip(".")
        return suffix in {str(e).lower().lstrip(".") for e in self.extensions}

    def matches_selection(self, paths: Iterable[Path]) -> bool:
        """True when this action makes sense for the current selection."""
        items = [Path(p) for p in paths]
        if not items:
            return False
        if len(items) > 1 and not self.multiple:
            return False
        has_file = any(not p.is_dir() for p in items)
        has_dir = any(p.is_dir() for p in items)
        if self.target == "files" and has_dir:
            return False
        if self.target == "folders" and has_file:
            return False
        if self.target == "both" and not (has_file and has_dir):
            return False
        return all(self.matches(p) for p in items if not p.is_dir())

    # ---- running --------------------------------------------------
    def argv(self, paths: list[Path], directory: Path) -> list[str]:
        """Expand the placeholders, or append the paths when the command has none."""
        files = [str(p) for p in paths]
        folders = [str(p) for p in paths if p.is_dir()] or [str(directory)]
        mapping: dict[str, list[str]] = {
            "%f": files[:1],
            "%F": files,
            "%u": [Path(f).as_uri() for f in files[:1]],
            "%U": [Path(f).as_uri() for f in files],
            "%d": folders[:1],
            "%D": folders,
            "%n": [paths[0].name] if paths else [directory.name],
        }
        argv: list[str] = []
        replaced = False
        for token in shlex.split(self.command):
            if token in mapping:
                argv.extend(mapping[token])
                replaced = True
                continue
            if any(marker in token for marker in mapping):
                expanded = token
                for marker, values in mapping.items():
                    if marker in expanded and values:
                        expanded = expanded.replace(marker, values[0])
                argv.append(expanded)
                replaced = True
                continue
            argv.append(token)
        if not replaced:
            argv.extend(files)
        return argv

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "command": self.command,
            "extensions": list(self.extensions),
            "multiple": bool(self.multiple),
            "target": self.target,
            "run_in_terminal": bool(self.run_in_terminal),
            "confirm": bool(self.confirm),
            "working_dir": self.working_dir,
        }


def _split_extensions(raw: Any) -> list[str]:
    if isinstance(raw, str):
        parts = raw.replace(";", ",").split(",")
    elif isinstance(raw, (list, tuple)):
        parts = [str(p) for p in raw]
    else:
        parts = []
    return [p.strip().lower().lstrip(".") for p in parts if str(p).strip()]


def load_actions(config: Any) -> list[CustomAction]:
    raw = config.get(CONFIG_KEY, []) or []
    if not isinstance(raw, list):
        return []
    actions: list[CustomAction] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        command = str(item.get("command", "")).strip()
        if not name or not command:
            continue
        target = str(item.get("target", "any") or "any")
        actions.append(
            CustomAction(
                name=name,
                command=command,
                extensions=_split_extensions(item.get("extensions") or []),
                multiple=bool(item.get("multiple", True)),
                target=target if target in TARGETS else "any",
                run_in_terminal=bool(item.get("run_in_terminal", False)),
                confirm=bool(item.get("confirm", False)),
                working_dir=str(item.get("working_dir", "") or ""),
            )
        )
    return actions


def save_actions(config: Any, actions: list[CustomAction]) -> None:
    config.set(CONFIG_KEY, [a.to_dict() for a in actions])


def run_action(action: CustomAction, paths: list[Path], directory: Path, preferred_terminal: str = "auto") -> None:
    """Start the command detached, without a shell, so nothing is interpolated twice."""
    cwd = Path(action.working_dir).expanduser() if action.working_dir else directory
    if not cwd.is_dir():
        cwd = directory
    argv = action.argv(paths, cwd)
    if action.run_in_terminal:
        terminal = _terminal_argv(preferred_terminal)
        if terminal is not None:
            argv = terminal + argv
    subprocess.Popen(  # noqa: S603 - argv list, no shell
        argv,
        cwd=str(cwd),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _terminal_argv(preferred: str) -> list[str] | None:
    candidates = [
        (preferred, ["-e"]) if preferred and preferred != "auto" else None,
        ("xterm", ["-e"]),
        ("kitty", []),
        ("alacritty", ["-e"]),
        ("foot", []),
        ("konsole", ["-e"]),
        ("xfce4-terminal", ["-e"]),
    ]
    for entry in candidates:
        if entry is None:
            continue
        binary, flag = entry
        path = shutil.which(binary)
        if path:
            return [path] + flag
    return None
