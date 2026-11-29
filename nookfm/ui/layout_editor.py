"""Layout editor: capture, name, switch, export and reset the window's arrangement.

Everything a layout stores is a normal setting, so a layout is a named snapshot of
keys the Settings pages already edit. Applying one writes those keys and the
window rebuilds itself from the config events, exactly as if each value had been
changed by hand. Nothing here bypasses the settings system.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# The keys a layout snapshot owns. Keep this list honest: a key only joins when
# it is a genuine arrangement choice, never a content choice.
LAYOUT_KEYS: tuple[tuple[str, Any], ...] = (
    ("sidebars.left_visible", True),
    ("sidebars.right_visible", True),
    ("sidebars.left_side", "left"),
    ("sidebars.left_width", 220),
    ("sidebars.right_width", 290),
    ("sidebars.density", "comfortable"),
    ("sidebars.section_order", []),
    ("appearance.show_toolbar", True),
    ("appearance.show_statusbar", True),
    ("appearance.show_breadcrumbs", True),
    ("appearance.topbar_elements", {}),
    ("appearance.topbar_order", []),
    ("appearance.icon_size", 48),
    ("appearance.grid_spacing", 6),
    ("appearance.layout", "classic"),
    ("files.default_view", "detailed"),
    ("inspector.section_order", []),
    ("inspector.hidden_sections", []),
    ("inspector.preview_height", 240),
    ("inspector.action_columns", 3),
    ("inspector.actions", None),
    ("inspector.show_add_button", True),
)

LAYOUT_KEY_SET = frozenset(key for key, _default in LAYOUT_KEYS)


def default_layout() -> dict[str, Any]:
    """The arrangement the app ships with."""
    return {key: default for key, default in LAYOUT_KEYS}


def capture_layout(config: Any) -> dict[str, Any]:
    """A snapshot of the arrangement as it stands right now."""
    snapshot: dict[str, Any] = {}
    for key, default in LAYOUT_KEYS:
        value = config.get(key, default)
        # JSON copies so later mutations of the config cannot reach back in.
        snapshot[key] = json.loads(json.dumps(value, default=str))
    return snapshot


def _sanitize(snapshot: Any) -> dict[str, Any]:
    """Keep only known layout keys with JSON-safe values; drop everything else."""
    if not isinstance(snapshot, dict):
        return {}
    clean: dict[str, Any] = {}
    for key, value in snapshot.items():
        if key not in LAYOUT_KEY_SET:
            continue
        try:
            clean[key] = json.loads(json.dumps(value, default=str))
        except Exception:
            continue
    return clean


def apply_layout(config: Any, snapshot: dict[str, Any]) -> int:
    """Write a snapshot's keys into the config. Returns how many keys were applied."""
    applied = 0
    for key, value in _sanitize(snapshot).items():
        config.set(key, value)
        applied += 1
    return applied


def saved_layouts(config: Any) -> dict[str, dict[str, Any]]:
    """All named layouts, name -> snapshot."""
    raw = config.get("appearance.saved_layouts", {}) or {}
    if not isinstance(raw, dict):
        return {}
    return {str(name): snap for name, snap in raw.items() if isinstance(snap, dict)}


def layout_names(config: Any) -> list[str]:
    return sorted(saved_layouts(config).keys())


def save_layout(config: Any, name: str, snapshot: dict[str, Any]) -> bool:
    """Store a snapshot under a name. Empty names and empty snapshots do nothing."""
    name = (name or "").strip()
    if not name:
        return False
    clean = _sanitize(snapshot)
    if not clean:
        return False
    layouts = saved_layouts(config)
    layouts[name] = clean
    config.set("appearance.saved_layouts", layouts)
    return True


def delete_layout(config: Any, name: str) -> bool:
    layouts = saved_layouts(config)
    if name not in layouts:
        return False
    del layouts[name]
    config.set("appearance.saved_layouts", layouts)
    return True


def apply_named_layout(config: Any, name: str) -> int:
    """Apply a saved layout by name; 0 when the name is unknown."""
    snapshot = saved_layouts(config).get(name)
    if snapshot is None:
        return 0
    return apply_layout(config, snapshot)


def export_layout(snapshot: dict[str, Any], target: Path) -> bool:
    """Write a snapshot to a small JSON file. False when there is nothing to write."""
    clean = _sanitize(snapshot)
    if not clean:
        return False
    payload = {"kind": "nookfm-layout", "version": 1, "layout": clean}
    Path(target).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return True


def import_layout(source: Path) -> dict[str, Any]:
    """Read a layout file back. Unknown keys and junk are dropped; junk files raise ValueError."""
    try:
        data = json.loads(Path(source).read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("not a layout file") from exc
    if isinstance(data, dict) and data.get("kind") == "nookfm-layout":
        data = data.get("layout")
    clean = _sanitize(data)
    if not clean:
        raise ValueError("no layout settings found")
    return clean
