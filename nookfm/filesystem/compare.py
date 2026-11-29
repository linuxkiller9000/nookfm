"""Compare two files: identical, different text (unified diff), or different binary."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path

MAX_TEXT_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class Comparison:
    kind: str  # "identical", "text", "binary", "too_large", "error"
    diff: str = ""
    added: int = 0
    removed: int = 0
    message: str = ""


def compare_files(a: Path, b: Path) -> Comparison:
    a, b = Path(a), Path(b)
    try:
        sa, sb = a.stat().st_size, b.stat().st_size
        if sa > MAX_TEXT_BYTES * 8 or sb > MAX_TEXT_BYTES * 8:
            return Comparison("too_large", message="Files are too large to compare here.")
        if sa == sb and a.read_bytes() == b.read_bytes():
            return Comparison("identical", message="The files are identical.")
        if sa > MAX_TEXT_BYTES or sb > MAX_TEXT_BYTES:
            return Comparison("too_large", message="Files differ, but are too large to show a text diff.")
        raw_a, raw_b = a.read_bytes(), b.read_bytes()
    except OSError as exc:
        return Comparison("error", message=str(exc))
    if b"\x00" in raw_a[:8192] or b"\x00" in raw_b[:8192]:
        return Comparison("binary", message=f"Binary files differ ({sa} and {sb} bytes).")
    try:
        ta = raw_a.decode("utf-8").splitlines(keepends=True)
        tb = raw_b.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        return Comparison("binary", message="The files differ and are not UTF-8 text.")
    lines = list(difflib.unified_diff(ta, tb, fromfile=str(a), tofile=str(b)))
    added = sum(1 for l in lines if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
    return Comparison("text", diff="".join(l if l.endswith("\n") else l + "\n" for l in lines), added=added, removed=removed)
