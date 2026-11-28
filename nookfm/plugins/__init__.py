"""NookFM Plugin Architecture (API v1.0)."""

from __future__ import annotations

from nookfm.plugins.api import (
    ContextMenuAction,
    MetadataProvider,
    NookPlugin,
    PluginContext,
    SidebarPageSpec,
    ToolbarAction,
)
from nookfm.plugins.manager import LoadedPlugin, PluginManager
from nookfm.plugins.manifest import PluginManifest, load_manifest

__all__ = [
    "ContextMenuAction",
    "LoadedPlugin",
    "MetadataProvider",
    "NookPlugin",
    "PluginContext",
    "PluginManager",
    "PluginManifest",
    "SidebarPageSpec",
    "ToolbarAction",
    "load_manifest",
]
