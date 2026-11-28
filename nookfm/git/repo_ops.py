"""Repository actions and history for the Git manager, run through the git CLI.

Reading is safe; every function that changes the repository is only called from
a button a person pressed.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from nookfm.git.status import find_repo_root, git_available

GIT_TIMEOUT_SECONDS = 20.0
_SEP = "\x1f"
_REC = "\x1e"


@dataclass(frozen=True)
class GitResult:
    ok: bool
    output: str = ""
    error: str = ""

    @property
    def message(self) -> str:
        return (self.error or self.output).strip()


@dataclass(frozen=True)
class Commit:
    sha: str
    short: str
    author: str
    when: str
    subject: str

    @property
    def line(self) -> str:
        return f"{self.short}  {self.subject}"


@dataclass(frozen=True)
class Branch:
    name: str
    current: bool
    upstream: str = ""


@dataclass
class RepoHistory:
    commits: list[Commit] = field(default_factory=list)
    error: str = ""


def _env() -> dict[str, str]:
    return {
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        # Never open an editor or ask for a password from inside the window.
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_EDITOR": "true",
        "GIT_PAGER": "cat",
    }


def run_git(root: Path, *args: str, timeout: float = GIT_TIMEOUT_SECONDS) -> GitResult:
    """Run one git command in `root` and hand back what it said."""
    if not git_available():
        return GitResult(False, error="git is not installed")
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return GitResult(False, error=str(exc))
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    return GitResult(proc.returncode == 0, out, err if proc.returncode != 0 else "")


def repo_root(path: Path) -> Optional[Path]:
    return find_repo_root(Path(path))


def remote_url(root: Path) -> str:
    result = run_git(root, "remote", "get-url", "origin")
    return result.output if result.ok else ""


def has_upstream(root: Path) -> bool:
    result = run_git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    return result.ok and bool(result.output)


def log_entries(root: Path, limit: int = 50) -> RepoHistory:
    """The most recent commits, newest first."""
    fmt = _SEP.join(["%H", "%h", "%an", "%ar", "%s"]) + _REC
    result = run_git(root, "log", f"-n{max(1, int(limit))}", f"--pretty=format:{fmt}")
    if not result.ok:
        # An empty repository has no HEAD yet; that is not an error worth showing.
        if "does not have any commits" in (result.error or "") or "unknown revision" in (result.error or ""):
            return RepoHistory()
        return RepoHistory(error=result.error or "git log failed")
    commits: list[Commit] = []
    for record in result.output.split(_REC):
        record = record.strip("\n")
        if not record:
            continue
        parts = record.split(_SEP)
        if len(parts) < 5:
            continue
        commits.append(Commit(parts[0], parts[1], parts[2], parts[3], parts[4]))
    return RepoHistory(commits=commits)


def branches(root: Path) -> list[Branch]:
    """Local branches with the current one marked and its upstream named."""
    fmt = _SEP.join(["%(refname:short)", "%(HEAD)", "%(upstream:short)"])
    result = run_git(root, "for-each-ref", "--format=" + fmt, "refs/heads")
    if not result.ok:
        return []
    out: list[Branch] = []
    for line in result.output.splitlines():
        parts = line.split(_SEP)
        if not parts or not parts[0]:
            continue
        name = parts[0]
        current = len(parts) > 1 and parts[1].strip() == "*"
        upstream = parts[2].strip() if len(parts) > 2 else ""
        out.append(Branch(name, current, upstream))
    return sorted(out, key=lambda b: (not b.current, b.name.lower()))


def stage(root: Path, paths: Iterable[Path]) -> GitResult:
    rel = _relative(root, paths)
    if not rel:
        return GitResult(False, error="Nothing selected")
    return run_git(root, "add", "--", *rel)


def unstage(root: Path, paths: Iterable[Path]) -> GitResult:
    rel = _relative(root, paths)
    if not rel:
        return GitResult(False, error="Nothing selected")
    result = run_git(root, "restore", "--staged", "--", *rel)
    if not result.ok:
        result = run_git(root, "reset", "HEAD", "--", *rel)
    return result


def discard(root: Path, paths: Iterable[Path]) -> GitResult:
    """Throw away changes for the named paths: unstage, restore tracked files, delete new ones."""
    rel = _relative(root, paths)
    if not rel:
        return GitResult(False, error="Nothing selected")
    errors: list[str] = []
    for one in rel:
        run_git(root, "restore", "--staged", "--", one)
        in_head = run_git(root, "cat-file", "-e", f"HEAD:{one}").ok
        if in_head:
            result = run_git(root, "checkout", "HEAD", "--", one)
        else:
            result = run_git(root, "clean", "-f", "--", one)
        if not result.ok:
            errors.append(result.error)
    if errors:
        return GitResult(False, error="; ".join(errors))
    return GitResult(True, output=f"Reverted {len(rel)} path(s)")


def commit(root: Path, message: str, paths: Optional[Iterable[Path]] = None, amend: bool = False) -> GitResult:
    """Commit the staged changes (or the named paths, which are staged first)."""
    text = (message or "").strip()
    if not text and not amend:
        return GitResult(False, error="Write a commit message first")
    if paths is not None:
        staged = stage(root, paths)
        if not staged.ok:
            return staged
    args = ["commit", "-m", text]
    if amend:
        args.append("--amend")
    result = run_git(root, *args)
    if not result.ok and "nothing to commit" in (result.output + result.error).lower():
        return GitResult(False, error="Nothing staged to commit")
    return result


def push(root: Path, *, set_upstream: bool = False) -> GitResult:
    args = ["push"]
    if set_upstream:
        args.append("-u")
    return run_git(root, *args, timeout=60.0)


def pull(root: Path) -> GitResult:
    return run_git(root, "pull", "--ff-only", timeout=60.0)


def fetch(root: Path) -> GitResult:
    return run_git(root, "fetch", "--quiet", timeout=60.0)


def checkout(root: Path, branch: str) -> GitResult:
    name = (branch or "").strip()
    if not name:
        return GitResult(False, error="Pick a branch first")
    return run_git(root, "checkout", name)


def create_branch(root: Path, name: str, *, switch: bool = True) -> GitResult:
    branch_name = (name or "").strip()
    if not branch_name:
        return GitResult(False, error="Name the new branch first")
    result = run_git(root, "checkout", "-b", branch_name) if switch else run_git(root, "branch", branch_name)
    return result


def commit_diff(root: Path, sha: str) -> str:
    result = run_git(root, "show", "--stat", "--patch", "--format=medium", sha)
    return result.output if result.ok else result.error


def _relative(root: Path, paths: Iterable[Path]) -> list[str]:
    rel: list[str] = []
    for path in paths:
        try:
            rel.append(str(Path(path).resolve().relative_to(Path(root).resolve())))
        except (ValueError, OSError):
            continue
    return rel
