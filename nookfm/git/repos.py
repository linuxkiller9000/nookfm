"""The list of repositories: find them, show their state, clone a new one.

Cloning uses the ssh keys already on the machine: git runs with terminal
prompts disabled, so a missing key fails with a message instead of hanging.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

from nookfm.git.repo_ops import GitResult, remote_url, run_git
from nookfm.git.status import find_repo_root, read_status

CLONE_TIMEOUT_SECONDS = 180.0


@dataclass(frozen=True)
class RepoEntry:
    root: Path
    name: str
    branch: str = ""
    changes: int = 0
    remote: str = ""

    @property
    def line(self) -> str:
        bits = [self.name]
        bits.append(self.branch or "detached")
        bits.append("clean" if not self.changes else f"{self.changes} change(s)")
        if self.remote:
            bits.append(self.remote)
        return "  ·  ".join(bits)


def clone_dir(config: Any) -> Path:
    configured = str(config.get("git.clone_dir", "") or "").strip()
    if configured:
        return Path(configured).expanduser()
    projects = Path.home() / "Projects"
    return projects if projects.is_dir() else Path.home()


def describe(root: Path) -> Optional[RepoEntry]:
    """Name, branch, change count and remote for one repository."""
    repo = find_repo_root(Path(root))
    if repo is None:
        return None
    status = read_status(repo)
    return RepoEntry(
        root=repo,
        name=repo.name,
        branch=status.branch,
        changes=len(status.files),
        remote=remote_url(repo),
    )


def discover(directories: Iterable[Path], *, depth: int = 1) -> list[RepoEntry]:
    """Repositories in the given folders, one level down by default."""
    seen: set[Path] = set()
    found: list[RepoEntry] = []
    for base in directories:
        base = Path(base).expanduser()
        if not base.is_dir():
            continue
        candidates = [base]
        if depth >= 1:
            try:
                candidates.extend(sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")))
            except OSError:
                continue
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            entry = describe(candidate)
            if entry is not None and entry.root not in {e.root for e in found}:
                found.append(entry)
    return sorted(found, key=lambda e: e.name.lower())


def known_roots(config: Any) -> list[Path]:
    raw = config.get("git.known_repos", []) or []
    out: list[Path] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            path = Path(item).expanduser()
            if path.is_dir():
                out.append(path)
    return out


def remember(config: Any, root: Path) -> None:
    repo = find_repo_root(Path(root))
    if repo is None:
        return
    roots = [str(p) for p in known_roots(config)]
    if str(repo) in roots:
        return
    roots.insert(0, str(repo))
    config.set("git.known_repos", roots[:40])


def forget(config: Any, root: Path) -> None:
    repo = find_repo_root(Path(root))
    target = str(repo) if repo is not None else str(Path(root))
    config.set("git.known_repos", [p for p in (config.get("git.known_repos", []) or []) if str(p) != target])


def clone(url: str, destination: Path, *, name: str = "") -> GitResult:
    """Clone a repository with the ssh keys that already work in a terminal."""
    text = (url or "").strip()
    if not text:
        return GitResult(False, error="Paste a repository URL first")
    if shutil.which("git") is None:
        return GitResult(False, error="git is not installed")
    dest = Path(destination).expanduser()
    # Clone into the folder you chose, under the repository's own name, like git does.
    folder = name.strip() or _name_from_url(text)
    target = dest / folder if folder else dest
    if target.exists() and any(target.iterdir()):
        return GitResult(False, error=f"{target} already exists and is not empty")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return GitResult(False, error=f"Could not create {target.parent}: {exc}")
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": os.environ.get(
            "GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new"
        ),
        "LC_ALL": "C",
    }
    try:
        proc = subprocess.run(
            ["git", "clone", "--progress", text, str(target)],
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT_SECONDS,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return GitResult(False, error=str(exc))
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        message = detail[-1] if detail else "git clone failed"
        if "Permission denied" in (proc.stderr or "") or "Could not read from remote" in (proc.stderr or ""):
            message = "The server refused the key: " + message
        return GitResult(False, error=message)
    return GitResult(True, output=str(target))


def _name_from_url(url: str) -> str:
    """The repository name git would use: the last path piece, without .git."""
    tail = url.rstrip("/").split("/")[-1].split(":")[-1]
    return tail[:-4] if tail.endswith(".git") else tail
