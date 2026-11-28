"""Memory-bounded text, source code, and Markdown preview reader."""

from __future__ import annotations

from pathlib import Path

MAX_PREVIEW_BYTES = 64 * 1024  # 64 KiB cap prevents loading huge logs/dumps into RAM


def read_text_preview(path: Path, max_bytes: int = MAX_PREVIEW_BYTES) -> tuple[str, bool, bool]:
    """Return (text, truncated, is_binary)."""
    from nookfm.core.rust_bridge import load_rust_core

    rs = load_rust_core()
    if rs is not None:
        text, truncated, is_bin = rs.read_text_preview_rs(str(path), max_bytes=max_bytes)
        return str(text), bool(truncated), bool(is_bin)
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            raw = fh.read(max_bytes)
        if b"\x00" in raw:
            return "", False, True
        text = raw.decode("utf-8", errors="replace")
        return text, size > max_bytes, False
    except OSError as exc:
        return f"Unable to read file: {exc}", False, False
