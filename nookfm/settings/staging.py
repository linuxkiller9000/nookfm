"""Staged settings: pages edit a pending copy and Apply writes it once.

The Settings pages call `core.config.get` and `core.config.set`. They are handed a
proxy whose `set` only records the change, so nothing restyles the window until the
person presses Apply. Apply writes every staged key inside one config batch: one disk
write, one restyle. The setting `settings.apply_instantly` (default off) turns staging
off and gives the old behavior back.
"""

from __future__ import annotations

import copy
import time
from typing import Any

INSTANT_KEY = "settings.apply_instantly"
_MISSING = object()


class StagedConfig:
    """Wraps the real config. Reads see pending values first; writes wait for apply()."""

    def __init__(self, real: Any) -> None:
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_pending", {})
        object.__setattr__(self, "_listeners", [])

    # ---- the config surface pages use -------------------------------------
    @property
    def instant(self) -> bool:
        return bool(self._real.get(INSTANT_KEY, False))

    def get(self, dotted_key: str, default: Any = None) -> Any:
        if dotted_key in self._pending:
            return copy.deepcopy(self._pending[dotted_key])
        return self._real.get(dotted_key, default)

    def set(self, dotted_key: str, value: Any, save: bool = True) -> None:
        if self.instant:
            self._real.set(dotted_key, value, save=save)
            return
        original = self._real.get(dotted_key, _MISSING)
        if original is not _MISSING and original == value:
            self._pending.pop(dotted_key, None)  # set back to the saved value: not a change
        else:
            self._pending[dotted_key] = copy.deepcopy(value)
        self._notify()

    def save(self) -> None:  # staged writes are saved by apply(); an explicit save is a no-op
        if self.instant:
            self._real.save()

    def batch(self):
        return self._real.batch()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    # ---- staging controls ---------------------------------------------------
    def add_listener(self, callback) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb(len(self._pending))
            except Exception:
                pass

    def pending_count(self) -> int:
        return len(self._pending)

    def pending_keys(self) -> list[str]:
        return sorted(self._pending)

    def apply(self) -> float:
        """Write every staged key in one batch. Returns the time it took in milliseconds."""
        start = time.perf_counter()
        if self._pending:
            staged = dict(self._pending)
            self._pending.clear()
            with self._real.batch():
                for key, value in staged.items():
                    self._real.set(key, value, save=True)
        elapsed = (time.perf_counter() - start) * 1000.0
        self._notify()
        return elapsed

    def revert(self) -> int:
        count = len(self._pending)
        self._pending.clear()
        self._notify()
        return count

    def flush_if_instant(self) -> None:
        if self.instant and self._pending:
            self.apply()


class StagedCore:
    """The core app as the Settings pages see it: the same object with the staged config."""

    def __init__(self, core: Any, config: StagedConfig) -> None:
        object.__setattr__(self, "_core", core)
        object.__setattr__(self, "config", config)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._core, name)
