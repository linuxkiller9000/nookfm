"""NookFM Settings Center."""

from __future__ import annotations

__all__ = ["SettingsWindow"]


def __getattr__(name: str):
    if name == "SettingsWindow":
        from nookfm.settings.window import SettingsWindow

        return SettingsWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
