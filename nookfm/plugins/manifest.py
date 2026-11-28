"""Plugin manifest schema and parser."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PluginManifest:
    plugin_id: str
    name: str
    version: str
    description: str
    author: str
    entry_point: str  # e.g. "plugin.py:WordCountPlugin"
    min_api_version: str = "1.0"
    dependencies: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    permissions_note: str = "Executes in-process with NookFM user permissions"
    manifest_path: Path = field(default_factory=lambda: Path("."))


def load_manifest(plugin_dir: Path) -> PluginManifest:
    for fname in ("plugin.json", "manifest.json"):
        candidate = plugin_dir / fname
        if candidate.is_file():
            raw: dict[str, Any] = json.loads(candidate.read_text(encoding="utf-8"))
            pid = str(raw.get("id") or raw.get("plugin_id") or plugin_dir.name).strip()
            name = str(raw.get("name") or pid).strip()
            version = str(raw.get("version") or "0.1.0").strip()
            entry = str(raw.get("entry_point") or "plugin.py:Plugin").strip()
            return PluginManifest(
                plugin_id=pid,
                name=name,
                version=version,
                description=str(raw.get("description") or "").strip(),
                author=str(raw.get("author") or "Unknown").strip(),
                entry_point=entry,
                min_api_version=str(raw.get("min_api_version") or raw.get("api_version") or "1.0"),
                dependencies=list(raw.get("dependencies") or []),
                capabilities=list(raw.get("capabilities") or []),
                permissions_note=str(
                    raw.get("permissions_note")
                    or "Runs in-process with full user application permissions (not sandboxed)."
                ),
                manifest_path=candidate,
            )
    raise FileNotFoundError(f"No plugin.json or manifest.json found in {plugin_dir}")
