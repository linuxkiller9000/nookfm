"""Documented NookFM Plugin API v1.0.

SECURITY NOTE: Plugins run in-process inside Python with the same OS permissions
as NookFM itself. They are error-isolated via exception handling, NOT sandboxed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from nookfm import __plugin_api_version__
from nookfm.conversion.registry import ConversionEngine
from nookfm.filesystem.browser import FileEntry
from nookfm.previews.manager import PreviewHandler
from nookfm.search.providers import SearchProvider


@dataclass
class ContextMenuAction:
    action_id: str
    label: str
    callback: Callable[[list[FileEntry], Path], None]
    targets: str = "any"  # "file", "folder", "any", "empty"
    shortcut: str = ""


@dataclass
class ToolbarAction:
    action_id: str
    label: str
    tooltip: str
    callback: Callable[[Path, list[FileEntry]], None]


@dataclass
class SidebarPageSpec:
    page_id: str
    title: str
    widget_factory: Callable[[Any], Any]


@dataclass
class SettingsPageSpec:
    page_id: str
    title: str
    widget_factory: Callable[[Any], Any]


class MetadataProvider(Protocol):
    provider_id: str

    def provide_metadata(self, entry: FileEntry) -> dict[str, str]:
        ...


class PluginContext:
    """Capability-rich API object passed to plugins during activate(ctx)."""

    api_version: str = __plugin_api_version__

    def __init__(self, plugin_id: str, manager: Any) -> None:
        self.plugin_id = plugin_id
        self._manager = manager
        self.app = manager.app

    def register_context_action(self, action: ContextMenuAction) -> None:
        self._manager._register_context_action(self.plugin_id, action)

    def register_toolbar_action(self, action: ToolbarAction) -> None:
        self._manager._register_toolbar_action(self.plugin_id, action)

    def register_sidebar_page(self, spec: SidebarPageSpec) -> None:
        self._manager._register_sidebar_page(self.plugin_id, spec)

    def register_settings_page(self, spec: SettingsPageSpec) -> None:
        self._manager._register_settings_page(self.plugin_id, spec)

    def register_preview_handler(self, handler: PreviewHandler) -> None:
        self.app.previews.register_handler(handler)

    def register_conversion_engine(self, engine: ConversionEngine) -> None:
        self.app.conversions.registry.register(engine)

    def register_metadata_provider(self, provider: MetadataProvider) -> None:
        self._manager._register_metadata_provider(self.plugin_id, provider)

    def register_search_provider(self, provider: SearchProvider) -> None:
        self.app.search.register_provider(provider)

    def register_shortcut(self, key_sequence: str, description: str, callback: Callable[[], None]) -> None:
        self._manager._register_shortcut(self.plugin_id, key_sequence, description, callback)

    def register_theme(self, name: str, theme_dict: dict[str, Any]) -> None:
        custom = dict(self.app.config.get("appearance.custom_themes", {}) or {})
        custom[name] = theme_dict
        self.app.config.set("appearance.custom_themes", custom)

    def get_setting(self, key: str, default: Any = None) -> Any:
        all_settings = self.app.config.get("plugins.plugin_settings", {}) or {}
        return (all_settings.get(self.plugin_id) or {}).get(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        all_settings = dict(self.app.config.get("plugins.plugin_settings", {}) or {})
        mine = dict(all_settings.get(self.plugin_id) or {})
        mine[key] = value
        all_settings[self.plugin_id] = mine
        self.app.config.set("plugins.plugin_settings", all_settings)

    def notify(self, message: str, level: str = "info") -> None:
        self.app.events.emit("ui.notify", {"message": message, "level": level})


class NookPlugin(Protocol):
    def activate(self, ctx: PluginContext) -> None:
        ...

    def deactivate(self) -> None:
        ...
