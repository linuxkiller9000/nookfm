"""One thing plays at a time: the music bar, the side preview and quick look share this."""

from __future__ import annotations

import weakref
from typing import Callable

_active: "dict[int, tuple[weakref.ref, str]]" = {}


def claim(owner: object, stop_name: str = "pause_for_other") -> None:
    """`owner` is starting to play: tell every other registered player to stop."""
    me = id(owner)
    for key, (ref, name) in list(_active.items()):
        if key == me:
            continue
        target = ref()
        if target is None:
            _active.pop(key, None)
            continue
        fn: Callable | None = getattr(target, name, None)
        _active.pop(key, None)
        if fn is not None:
            try:
                fn()
            except Exception:
                pass
    _active[me] = (weakref.ref(owner), stop_name)


def release(owner: object) -> None:
    _active.pop(id(owner), None)


def stop_all() -> None:
    """Stop every player (used before a file opens in a separate app)."""
    for key, (ref, name) in list(_active.items()):
        _active.pop(key, None)
        target = ref()
        fn = getattr(target, name, None) if target is not None else None
        if fn is not None:
            try:
                fn()
            except Exception:
                pass
