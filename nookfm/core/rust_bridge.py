"""Bridge between NookFM's Python/PySide6 UI and the native Rust core (`nookfm._nookfm_rs`).

When compiled with `./scripts/build_rust.sh` (via maturin or cargo), core scanning,
hashing, search, batch planning/execution, archive I/O, MIME/desktop parsing, XDG Trash,
and atomic config I/O execute in compiled Rust outside the Python GIL. If the native
extension has not yet been built on the machine, NookFM falls back transparently to its
pure-Python implementations so startup and unit tests always work cleanly.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RustBackendStatus:
    active: bool
    name: str
    version: str
    target_arch: str
    features: tuple[str, ...]
    fallback_reason: str = ""


_CACHED_MODULE: Any = None
_TRIED_LOAD: bool = False
_LAST_ERROR: str = ""


def _should_disable_rust() -> bool:
    return os.environ.get("NOOKFM_DISABLE_RUST", "").strip().lower() in ("1", "true", "yes")


def load_rust_core(*, force_reload: bool = False) -> Any:
    """Return the compiled `nookfm._nookfm_rs` module or None when unavailable."""
    global _CACHED_MODULE, _TRIED_LOAD, _LAST_ERROR
    if _should_disable_rust():
        _LAST_ERROR = "Disabled via NOOKFM_DISABLE_RUST"
        return None
    if _TRIED_LOAD and not force_reload:
        return _CACHED_MODULE
    _TRIED_LOAD = True
    try:
        from nookfm import _nookfm_rs  # type: ignore[attr-defined]

        _CACHED_MODULE = _nookfm_rs
        _LAST_ERROR = ""
        return _CACHED_MODULE
    except ImportError as exc:
        _CACHED_MODULE = None
        _LAST_ERROR = f"Native extension not compiled ({exc}); run ./scripts/build_rust.sh"
        logger.debug("Rust core unavailable, using Python fallback: %s", exc)
        return None


def has_rust_core() -> bool:
    return load_rust_core() is not None


def rust_backend_status() -> RustBackendStatus:
    mod = load_rust_core()
    if mod is None:
        return RustBackendStatus(
            active=False,
            name="python-fallback",
            version="fallback",
            target_arch="native",
            features=(),
            fallback_reason=_LAST_ERROR or "Native extension not compiled",
        )
    try:
        info = mod.backend_info()
        return RustBackendStatus(
            active=True,
            name=str(getattr(info, "name", "nookfm_rs")),
            version=str(getattr(info, "version", "2.0.0")),
            target_arch=str(getattr(info, "target_arch", "unknown")),
            features=tuple(getattr(info, "features", ()) or ()),
            fallback_reason="",
        )
    except Exception as exc:
        return RustBackendStatus(
            active=False,
            name="python-fallback",
            version="error",
            target_arch="unknown",
            features=(),
            fallback_reason=str(exc),
        )


def make_cancel_token() -> Any:
    """Create a Rust `CancelToken` when native core is active, else None."""
    mod = load_rust_core()
    if mod is None:
        return None
    try:
        return mod.CancelToken()
    except Exception:
        return None
