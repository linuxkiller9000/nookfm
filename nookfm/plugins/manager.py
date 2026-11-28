"""Plugin discovery, loading, error isolation, enable/disable, and lifecycle."""

from __future__ import annotations

import importlib.util
import logging
import shutil
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from nookfm import __plugin_api_version__
from nookfm.plugins.api import (
    ContextMenuAction,
    MetadataProvider,
    PluginContext,
    SettingsPageSpec,
    SidebarPageSpec,
    ToolbarAction,
)
from nookfm.plugins.manifest import PluginManifest, load_manifest

logger = logging.getLogger(__name__)


@dataclass
class LoadedPlugin:
    manifest: PluginManifest
    directory: Path
    enabled: bool = True
    loaded: bool = False
    error: str = ""
    instance: Optional[Any] = None


class PluginManager:
    """Discovers and manages in-process NookFM plugins with error isolation."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.plugins_dir: Path = app.paths.plugins_dir
        self._plugins: dict[str, LoadedPlugin] = {}
        self._context_actions: list[tuple[str, ContextMenuAction]] = []
        self._toolbar_actions: list[tuple[str, ToolbarAction]] = []
        self._sidebar_pages: list[tuple[str, SidebarPageSpec]] = []
        self._settings_pages: list[tuple[str, SettingsPageSpec]] = []
        self._metadata_providers: list[tuple[str, MetadataProvider]] = []
        self._shortcuts: list[tuple[str, str, str, Callable[[], None]]] = []

    def discover_and_load(self) -> list[LoadedPlugin]:
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        disabled = set(self.app.config.get("plugins.disabled_plugins", []) or [])

        for child in sorted(self.plugins_dir.iterdir(), key=lambda p: p.name.lower()):
            if not child.is_dir():
                continue
            try:
                manifest = load_manifest(child)
            except Exception as exc:
                pid = child.name
                dummy = PluginManifest(
                    plugin_id=pid,
                    name=pid,
                    version="0.0.0",
                    description="Invalid plugin manifest",
                    author="Unknown",
                    entry_point="",
                )
                self._plugins[pid] = LoadedPlugin(
                    manifest=dummy,
                    directory=child,
                    enabled=False,
                    loaded=False,
                    error=str(exc),
                )
                continue

            is_enabled = manifest.plugin_id not in disabled
            record = LoadedPlugin(manifest=manifest, directory=child, enabled=is_enabled)
            self._plugins[manifest.plugin_id] = record
            if is_enabled:
                self._activate_record(record)

        return list(self._plugins.values())

    def _activate_record(self, record: LoadedPlugin) -> None:
        m = record.manifest
        if not self._is_api_compatible(m.min_api_version):
            record.loaded = False
            record.error = f"Incompatible API version: requires {m.min_api_version}, host is {__plugin_api_version__}"
            return
        try:
            rel_file, cls_name = m.entry_point.split(":", 1) if ":" in m.entry_point else (m.entry_point, "Plugin")
            entry_path = (record.directory / rel_file).resolve()
            if not entry_path.is_file():
                raise FileNotFoundError(f"Entry point file missing: {entry_path}")

            mod_name = f"nookfm_user_plugin_{m.plugin_id.replace('-', '_')}"
            spec = importlib.util.spec_from_file_location(mod_name, str(entry_path))
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load module spec for {entry_path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)

            plugin_obj = getattr(module, cls_name)
            instance = plugin_obj() if callable(plugin_obj) else plugin_obj
            ctx = PluginContext(m.plugin_id, self)
            if hasattr(instance, "activate"):
                instance.activate(ctx)
            record.instance = instance
            record.loaded = True
            record.error = ""
            logger.info("Loaded plugin %s v%s", m.name, m.version)
        except Exception:
            record.loaded = False
            record.error = traceback.format_exc(limit=6)
            logger.exception("Plugin '%s' failed during load/activate", m.plugin_id)

    def _deactivate_record(self, record: LoadedPlugin) -> None:
        pid = record.manifest.plugin_id
        if record.instance is not None and hasattr(record.instance, "deactivate"):
            try:
                record.instance.deactivate()
            except Exception:
                logger.exception("Plugin '%s' deactivate() raised", pid)
        record.instance = None
        record.loaded = False
        self._context_actions = [item for item in self._context_actions if item[0] != pid]
        self._toolbar_actions = [item for item in self._toolbar_actions if item[0] != pid]
        self._sidebar_pages = [item for item in self._sidebar_pages if item[0] != pid]
        self._settings_pages = [item for item in self._settings_pages if item[0] != pid]
        self._metadata_providers = [item for item in self._metadata_providers if item[0] != pid]
        self._shortcuts = [item for item in self._shortcuts if item[0] != pid]

    def set_enabled(self, plugin_id: str, enabled: bool) -> bool:
        rec = self._plugins.get(plugin_id)
        if not rec:
            return False
        disabled = set(self.app.config.get("plugins.disabled_plugins", []) or [])
        if enabled:
            disabled.discard(plugin_id)
            rec.enabled = True
            if not rec.loaded:
                self._activate_record(rec)
        else:
            disabled.add(plugin_id)
            rec.enabled = False
            if rec.loaded:
                self._deactivate_record(rec)
        self.app.config.set("plugins.disabled_plugins", sorted(disabled))
        self.app.events.emit("plugins.changed", plugin_id)
        return True

    def reload_plugin(self, plugin_id: str) -> bool:
        rec = self._plugins.get(plugin_id)
        if not rec:
            return False
        self._deactivate_record(rec)
        if rec.enabled:
            self._activate_record(rec)
        self.app.events.emit("plugins.changed", plugin_id)
        return rec.loaded

    def install_from_directory(self, source_dir: Path) -> LoadedPlugin:
        manifest = load_manifest(source_dir)
        target_dir = self.plugins_dir / manifest.plugin_id
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.copytree(source_dir, target_dir)
        rec = LoadedPlugin(manifest=load_manifest(target_dir), directory=target_dir, enabled=True)
        self._plugins[manifest.plugin_id] = rec
        self._activate_record(rec)
        self.app.events.emit("plugins.changed", manifest.plugin_id)
        return rec

    def remove_plugin(self, plugin_id: str) -> bool:
        rec = self._plugins.pop(plugin_id, None)
        if not rec:
            return False
        self._deactivate_record(rec)
        if rec.directory.exists():
            shutil.rmtree(rec.directory)
        self.app.events.emit("plugins.changed", plugin_id)
        return True

    def list_plugins(self) -> list[LoadedPlugin]:
        return sorted(self._plugins.values(), key=lambda p: p.manifest.name.lower())

    def context_actions(self, target_kind: str) -> list[ContextMenuAction]:
        return [
            act
            for _, act in self._context_actions
            if act.targets == "any" or act.targets == target_kind
        ]

    def toolbar_actions(self) -> list[ToolbarAction]:
        return [act for _, act in self._toolbar_actions]

    def sidebar_pages(self) -> list[SidebarPageSpec]:
        return [spec for _, spec in self._sidebar_pages]

    def settings_pages(self) -> list[SettingsPageSpec]:
        return [spec for _, spec in self._settings_pages]

    def collect_metadata(self, entry: Any) -> dict[str, str]:
        extra: dict[str, str] = {}
        for pid, prov in self._metadata_providers:
            try:
                data = prov.provide_metadata(entry)
                if isinstance(data, dict):
                    for k, v in data.items():
                        extra[str(k)] = str(v)
            except Exception:
                logger.exception("Plugin metadata provider '%s' failed", pid)
        return extra

    def shortcuts(self) -> list[tuple[str, str, str, Callable[[], None]]]:
        return list(self._shortcuts)

    def _register_context_action(self, pid: str, action: ContextMenuAction) -> None:
        self._context_actions.append((pid, action))

    def _register_toolbar_action(self, pid: str, action: ToolbarAction) -> None:
        self._toolbar_actions.append((pid, action))

    def _register_sidebar_page(self, pid: str, spec: SidebarPageSpec) -> None:
        self._sidebar_pages.append((pid, spec))

    def _register_settings_page(self, pid: str, spec: SettingsPageSpec) -> None:
        self._settings_pages.append((pid, spec))

    def _register_metadata_provider(self, pid: str, provider: MetadataProvider) -> None:
        self._metadata_providers.append((pid, provider))

    def _register_shortcut(self, pid: str, seq: str, desc: str, cb: Callable[[], None]) -> None:
        self._shortcuts.append((pid, seq, desc, cb))

    @staticmethod
    def _is_api_compatible(min_ver: str) -> bool:
        try:
            req = tuple(int(x) for x in min_ver.split("."))
            cur = tuple(int(x) for x in __plugin_api_version__.split("."))
            return cur[0] == req[0] and cur >= req
        except ValueError:
            return True
