"""Repository status and file diffs, read from the git CLI with an argv list."""

from __future__ import annotations

import shutil
import subprocess
import threading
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
    ahead: int = 0
    behind: int = 0

    @property
    def tracking_note(self) -> str:
        """How far the branch is from its upstream, in words."""
        parts: list[str] = []
        if self.ahead:
            parts.append(f"{self.ahead} to push")
        if self.behind:
            parts.append(f"{self.behind} to pull")
        return ", ".join(parts)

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
        if line.startswith("# branch.ab "):
            parts = line.split()
            try:
                for part in parts[1:]:
                    if part.startswith("+"):
                        status.ahead = int(part[1:])
                    elif part.startswith("-"):
                        status.behind = int(part[1:])
            except ValueError:
                pass
            continue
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


@dataclass(frozen=True)
class RepoSummary:
    """The handful of facts a repository card shows."""

    root: Path
    name: str
    branch: str = ""
    changes: int = 0
    untracked: int = 0
    ahead: int = 0
    behind: int = 0
    detached: bool = False
    error: str = ""

    @property
    def dirty(self) -> bool:
        return bool(self.changes or self.untracked)

    @property
    def badge(self) -> str:
        if self.error:
            return "git error"
        if not self.dirty:
            return "clean"
        total = self.changes + self.untracked
        return f"{total} changed"

    @property
    def tracking(self) -> str:
        bits = []
        if self.ahead:
            bits.append(f"{self.ahead} ahead")
        if self.behind:
            bits.append(f"{self.behind} behind")
        return ", ".join(bits)


_SUMMARY_CACHE: dict[str, tuple[tuple[float, ...], RepoSummary]] = {}
_SUMMARY_LOCK = threading.Lock()


def is_git_repo_dir(path: Path) -> bool:
    """Cheap check: a folder that carries a .git entry, without asking git."""
    try:
        return path.is_dir() and (path / ".git").exists()
    except OSError:
        return False


def _repo_signature(root: Path) -> tuple[float, ...]:
    marks: list[float] = []
    for rel in (".git/HEAD", ".git/index", ".git/refs"):
        try:
            marks.append((root / rel).stat().st_mtime)
        except OSError:
            marks.append(0.0)
    return tuple(marks)


def summarize_repo(path: Path, *, use_cache: bool = True) -> Optional[RepoSummary]:
    """Branch and change counts for the repository a folder belongs to, or None."""
    root = path if path.is_dir() else path.parent
    if not is_git_repo_dir(root) or not git_available():
        return None
    key = str(root)
    signature = _repo_signature(root)
    if use_cache:
        with _SUMMARY_LOCK:
            hit = _SUMMARY_CACHE.get(key)
        if hit is not None and hit[0] == signature:
            return hit[1]
    summary = _read_summary(root)
    with _SUMMARY_LOCK:
        _SUMMARY_CACHE[key] = (signature, summary)
    return summary


def cached_repo_summary(path: Path) -> Optional[RepoSummary]:
    """A summary already computed for this repo state, without running git."""
    root = path if path.is_dir() else path.parent
    key = str(root)
    with _SUMMARY_LOCK:
        hit = _SUMMARY_CACHE.get(key)
    if hit is None or hit[0] != _repo_signature(root):
        return None
    return hit[1]


def _read_summary(root: Path) -> RepoSummary:
    try:
        proc = _run(root, ["status", "--porcelain=v2", "--branch", "--untracked-files=normal"], timeout=3.0)
    except (OSError, subprocess.SubprocessError) as exc:
        return RepoSummary(root=root, name=root.name, error=str(exc))
    if proc.returncode != 0:
        return RepoSummary(root=root, name=root.name, error=(proc.stderr or "git status failed").strip())

    branch = ""
    detached = False
    ahead = behind = 0
    changes = untracked = 0
    for line in proc.stdout.splitlines():
        if line.startswith("# branch.head "):
            head = line[len("# branch.head "):].strip()
            if head == "(detached)":
                detached = True
            else:
                branch = head
            continue
        if line.startswith("# branch.ab "):
            for token in line[len("# branch.ab "):].split():
                try:
                    if token.startswith("+"):
                        ahead = int(token[1:])
                    elif token.startswith("-"):
                        behind = int(token[1:])
                except ValueError:
                    pass
            continue
        if line.startswith("#"):
            continue
        if line.startswith("? "):
            untracked += 1
        elif line[:2] in ("1 ", "2 ", "u "):
            changes += 1
    return RepoSummary(
        root=root,
        name=root.name,
        branch=branch or ("detached" if detached else ""),
        changes=changes,
        untracked=untracked,
        ahead=ahead,
        behind=behind,
        detached=detached,
    )


def clear_summary_cache() -> None:
    with _SUMMARY_LOCK:
        _SUMMARY_CACHE.clear()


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
