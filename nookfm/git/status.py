"""Repository status and file diffs, read from the git CLI with an argv list."""

from __future__ import annotations

import shutil
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

GIT_TIMEOUT_SECONDS = 6.0

CODE_LABELS = {
    "M": "modified",
    "A": "added",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "U": "conflicted",
    "T": "type changed",
    "?": "untracked",
    "!": "ignored",
}


def git_available() -> bool:
    return shutil.which("git") is not None


@dataclass(frozen=True)
class FileStatus:
    path: Path
    code: str
    staged: bool = False

    @property
    def label(self) -> str:
        return CODE_LABELS.get(self.code, "changed")


@dataclass
class RepoStatus:
    root: Optional[Path] = None
    branch: str = ""
    files: dict[Path, FileStatus] = field(default_factory=dict)
    error: str = ""

    @property
    def is_repo(self) -> bool:
        return self.root is not None and not self.error

    def for_path(self, path: Path) -> Optional[FileStatus]:
        return self.files.get(path)

    def summary(self) -> str:
        if not self.is_repo:
            return ""
        if not self.files:
            return f"{self.branch} · clean" if self.branch else "clean"
        counts: dict[str, int] = {}
        for st in self.files.values():
            counts[st.code] = counts.get(st.code, 0) + 1
        parts = [f"{counts[c]} {CODE_LABELS.get(c, 'changed')}" for c in sorted(counts)]
        head = f"{self.branch} · " if self.branch else ""
        return head + ", ".join(parts)


def _run(root: Path, args: list[str], timeout: float = GIT_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env={"GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C", "PATH": "/usr/local/bin:/usr/bin:/bin"},
    )


def find_repo_root(path: Path) -> Optional[Path]:
    """The nearest directory at or above ``path`` that holds a .git entry."""
    if not git_available():
        return None
    start = path if path.is_dir() else path.parent
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _code_from_xy(xy: str) -> tuple[str, bool]:
    index, worktree = xy[0], xy[1]
    if worktree not in ". ":
        return worktree, False
    if index not in ". ":
        return index, True
    return "M", False


def read_status(root: Optional[Path]) -> RepoStatus:
    """Parse ``git status --porcelain=v2 --branch`` for the repo containing root."""
    if not git_available():
        return RepoStatus(error="git is not installed")
    repo = find_repo_root(root) if root is not None else None
    if repo is None:
        return RepoStatus(error="not a git repository")
    try:
        proc = _run(repo, ["status", "--porcelain=v2", "--branch", "--untracked-files=normal"])
    except (OSError, subprocess.SubprocessError) as exc:
        return RepoStatus(root=repo, error=str(exc))
    if proc.returncode != 0:
        return RepoStatus(root=repo, error=(proc.stderr or "git status failed").strip())

    status = RepoStatus(root=repo)
    for line in proc.stdout.splitlines():
        if line.startswith("# branch.head "):
            head = line[len("# branch.head "):].strip()
            status.branch = "" if head == "(detached)" else head
            continue
        if line.startswith("#"):
            continue
        if line.startswith("? "):
            status.files[repo / line[2:]] = FileStatus(repo / line[2:], "?", False)
            continue
        if line.startswith("! "):
            continue
        if line.startswith("1 "):
            parts = line.split(" ", 8)
            if len(parts) < 9:
                continue
            code, staged = _code_from_xy(parts[1])
            path = repo / parts[8]
            status.files[path] = FileStatus(path, code, staged)
            continue
        if line.startswith("2 "):
            parts = line.split(" ", 9)
            if len(parts) < 10:
                continue
            code, staged = _code_from_xy(parts[1])
            path = repo / parts[9].split("\t")[0]
            status.files[path] = FileStatus(path, code if code != "M" else "R", staged)
            continue
        if line.startswith("u "):
            parts = line.split(" ", 10)
            if len(parts) < 11:
                continue
            path = repo / parts[10]
            status.files[path] = FileStatus(path, "U", False)
    return status


def diff_text(root: Optional[Path], path: Path, staged: bool = False, context: int = 3) -> str:
    """Unified diff for one file, including untracked files and binary notices."""
    if not git_available():
        return "git is not installed"
    repo = find_repo_root(root if root is not None else path)
    if repo is None:
        return "not a git repository"
    args = ["diff", "--no-color", f"-U{int(context)}"]
    if staged:
        args.append("--cached")
    args.extend(["--", str(path)])
    try:
        proc = _run(repo, args)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"git diff failed: {exc}"
    if proc.returncode != 0:
        return (proc.stderr or "git diff failed").strip()
    text = proc.stdout
    if not text.strip():
        status = read_status(repo)
        entry = status.for_path(path)
        if entry is not None and entry.code == "?":
            try:
                body = path.read_text(errors="replace")
            except OSError as exc:
                return f"cannot read {path.name}: {exc}"
            lines = body.splitlines()
            header = f"new file: {path.name} ({len(lines)} lines)"
            numbered = "\n".join(f"+{ln}" for ln in lines[:400])
            more = "" if len(lines) <= 400 else f"\n... {len(lines) - 400} more lines"
            return f"{header}\n\n{numbered}{more}"
        if entry is not None and entry.staged:
            return "No changes in the working tree. This file is staged only."
        return "No changes in this file."
    return text


class GitStatusService:
    """Runs git status and diffs on a worker thread so the window never waits."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="git-status")
        self._cache: dict[Path, RepoStatus] = {}

    def cached(self, root: Optional[Path]) -> Optional[RepoStatus]:
        if root is None:
            return None
        return self._cache.get(root)

    def status_async(self, root: Optional[Path]) -> Future:
        def work() -> RepoStatus:
            status = read_status(root)
            key = status.root or (root if root is not None else Path("."))
            self._cache[key] = status
            return status

        return self._pool.submit(work)

    def diff_async(
        self, root: Optional[Path], path: Path, staged: bool = False, context: int = 3
    ) -> Future:
        return self._pool.submit(diff_text, root, path, staged, context)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False)
