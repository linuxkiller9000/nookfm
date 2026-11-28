"""User-defined commands that run on the current selection, the way Thunar's custom actions do."""

from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_KEY = "actions.custom"


@dataclass
class CustomAction:
    name: str
    command: str
    extensions: list[str] = field(default_factory=list)
    multiple: bool = True

    def matches(self, path: Path) -> bool:
        if not self.extensions:
            return True
        suffix = path.suffix.lower().lstrip(".")
        return suffix in {str(e).lower().lstrip(".") for e in self.extensions}

    def argv(self, paths: list[Path], directory: Path) -> list[str]:
        """Expand %f/%F/%d/%D/%n placeholders, or append the paths when there are none."""
        files = [str(p) for p in paths]
        folders = [str(p) for p in paths if p.is_dir()] or [str(directory)]
        mapping: dict[str, list[str]] = {
            "%f": files[:1],
            "%F": files,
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
            else:
                argv.append(token)
        if not replaced:
            argv.extend(files)
        return argv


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
        exts = item.get("extensions") or []
        actions.append(
            CustomAction(
                name=name,
                command=command,
                extensions=[str(e) for e in exts] if isinstance(exts, list) else [],
                multiple=bool(item.get("multiple", True)),
            )
        )
    return actions


def save_actions(config: Any, actions: list[CustomAction]) -> None:
    config.set(
        CONFIG_KEY,
        [
            {
                "name": a.name,
                "command": a.command,
                "extensions": list(a.extensions),
                "multiple": bool(a.multiple),
            }
            for a in actions
        ],
    )


def run_action(action: CustomAction, paths: list[Path], directory: Path) -> None:
    """Start the command detached, without a shell, so nothing is interpolated twice."""
    subprocess.Popen(  # noqa: S603 - argv list, no shell
        action.argv(paths, directory),
        cwd=str(directory),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
