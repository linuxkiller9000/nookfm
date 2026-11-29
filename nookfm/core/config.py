"""Persistent configuration schema and manager for NookFM."""

from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.ui.layouts import DEFAULT_TOPBAR_ELEMENTS

logger = logging.getLogger(__name__)

DEFAULT_SHORTCUTS: dict[str, str] = {
    "new_window": "Ctrl+N",
    "new_tab": "Ctrl+T",
    "close_tab": "Ctrl+W",
    "focus_location": "Ctrl+L",
    "search": "Ctrl+F",
    "quick_filter": "Ctrl+Shift+F",
    "search_alt": "Ctrl+S",
    "select_pattern": "Ctrl+Shift+S",
    "toggle_hidden": "Ctrl+H",
    "copy": "Ctrl+C",
    "cut": "Ctrl+X",
    "paste": "Ctrl+V",
    "undo": "Ctrl+Z",
    "select_all": "Ctrl+A",
    "refresh": "Ctrl+R",
    "refresh_alt": "F5",
    "back": "Alt+Left",
    "forward": "Alt+Right",
    "up": "Alt+Up",
    "new_folder": "Ctrl+Shift+N",
    "rename": "F2",
    "trash": "Delete",
    "permanent_delete": "Shift+Delete",
    "properties": "Ctrl+I",
    "quick_preview": "Space",
    "zoxide_jump": "Ctrl+J",
    "open_terminal": "F4",
    "open_converter": "Ctrl+Shift+C",
    "batch_actions": "Ctrl+B",
    "toggle_split": "F3",
    "toggle_inspector": "F9",
    "toggle_split_alt": "Ctrl+\\",
    "switch_pane": "F6",
    "swap_panes": "Ctrl+Shift+U",
    "open_settings": "Ctrl+,",
    "shortcut_overlay": "Ctrl+/",
    "command_palette": "Ctrl+K",
    "layout_editor": "Ctrl+Shift+E",
    "toggle_web": "Ctrl+Shift+B",
    "toggle_terminal": "Ctrl+`",
    "git_manager": "Ctrl+Shift+G",
    "connect_server": "Ctrl+Shift+N",
    "git_repos": "Ctrl+Shift+R",
}


def default_config() -> dict[str, Any]:
    """Return full default settings dictionary with conservative low-RAM defaults."""
    return {
        "settings": {
            "apply_instantly": False,  # False: Settings stages changes until Apply; True: every change applies at once
        },
        "design": {
            "home_page": False,  # a Home view with pinned and recent folders
            "home_recent_limit": 12,
            "home_recent": [],
            "hover_chrome": False,  # the status bar shows only when the pointer reaches the bottom edge
            "thick_seek": False,  # a thicker music bar seek slider (Hearth look)
            "toast_shows_shortcut": False,  # toasts name the key that triggered them
            "variants": True,  # offer dark, light and accent variants of each design
            "presets": True,  # design presets restyle the Settings window too; off keeps the plain Hearth one
        },
        "music": {
            "stop_on_close": True,  # stop playback when the window/app closes (kept only in background mode if off)
        },
        "general": {
            "startup_location": str(Path.home()),
            "startup_tabs": [],
            "restore_session": True,
            "restore_split_state": True,
            "background_mode": False,  # keep a resident process for instant window opens
            "click_mode": "double",  # "single" or "double"
            "confirm_trash": False,
            "confirm_permanent_delete": True,
            "language": "en",
            "date_format": "%Y-%m-%d %H:%M",
            "preferred_terminal": "auto",
        },
        "appearance": {
            # The look each part uses. "atlas" is the default; any registered look id
            # works, and Classic everywhere restores the old interface exactly.
            "part_styles": {
                "toolbar": "atlas",
                "sidebar": "atlas",
                "files": "atlas",
                "inspector": "atlas",
                "statusbar": "atlas",
                "dialogs": "atlas",
                "media": "atlas",
                "musicbar": "atlas",
                "terminal": "atlas",
                "settings": "atlas",
            },
            "ui_style": "atlas",
            "address_bar_position": "top",  # "top" or "bottom" (Compact Rail uses bottom)
            "element_style": "default",  # see nookfm.design.elements; a preset picks one, you can override
            "design_preset": "atlas",  # one of nookfm.design.presets
            "design_preset_backup": {},  # what the first applied preset replaced, for Restore previous
            "settings_variant": "atlas",
            "theme": "Hearth Dark",
            "layout": "classic",  # "classic", "zen_sidebar", "zen_single", "zen_compact", "zen_clean"
            "split_orientation": "horizontal",  # "horizontal" or "vertical"
            "accent_color": "",  # empty = use theme preset accent
            "bg_color": "",
            "text_color": "",
            "selection_color": "",
            "font_family": "Sans Serif",
            "font_size": 11,
            "icon_size": 56,
            "grid_spacing": 10,
            "row_height": 32,
            "density": "comfortable",  # "compact", "comfortable", "spacious"
            "animation_intensity": "subtle",  # "off", "subtle", "normal"
            "animation_speed": 1.0,
            "reduced_motion": False,
            "show_toolbar": True,
            "show_breadcrumbs": True,
            "show_statusbar": True,
            "show_extensions": True,
            "auto_collapse_single_tab": True,
            "single_tab_collapse_delay_ms": 220,
            "topbar_elements": copy.deepcopy(DEFAULT_TOPBAR_ELEMENTS),
            "thumbnail_size": 96,
            "file_labels": "two_lines",  # "single_line", "two_lines", "full"
            "link_cards": True,  # card thumbnails for .url, .webloc and .desktop shortcuts
            "repo_cards": True,  # card thumbnails for folders that are git repositories
            "repo_card_changes": True,  # show the uncommitted change count on a repo card
            "custom_themes": {},
        },
        "browser": {
            # Built-in web tab. Off by default: it needs the optional qt6-webengine package (see ui/web_tab.py COST_NOTE).
            "builtin": False,
            "page_theme": "auto",  # web pages: auto follows the app theme, or dark / light
            "adblock": True,  # built-in ad and tracker blocker for the web tab (filter lists, per-site switch)
            "adblock_ubo": True,  # uBlock Origin scriptlets, redirect resources and procedural filters (GPLv3 parts)
            "link_open": "nook",  # opening a .url file: "nook" (built-in browser tab) or "external" (default browser)
            "block_autoplay": True,  # web pages need a click before video or audio plays
            "adblock_allow": [],  # sites where blocking is switched off
            "downloader": True,  # media downloader button in the web tab (needs yt-dlp and ffmpeg)
            "download_folder": "",  # empty: ~/Downloads
            "download_mode": "audio",
            "download_audio_format": "mp3",
            "download_audio_quality": "192",
            "download_video_format": "mp4",
            "download_video_quality": "1080",
            "address_bar_urls": True,  # a web address typed in the address bar opens in the web tab or the default browser
        },
        "files": {
            "list_icon_size": 32,  # 16-48; the shipped icon pack carries a small label, so 32 reads cleanly
            "show_hidden": False,
            "sort_by": "name",  # "name", "size", "type", "modified"
            "sort_ascending": True,
            "folders_first": True,
            "default_view": "detailed",  # "grid", "detailed", "compact", "gallery", "column", "tree"
            "visible_columns": ["name", "size", "type", "modified", "git", "tags"],
            "tags_enabled": True,
            "compare_files": True,  # Compare Files when two files are selected
            "live_refresh": True,  # folder views follow outside changes, and leave a folder that was deleted
            "replace_to_trash": True,  # Replace sends the old item to Trash so Undo can bring it back
            "disk_usage": True,  # Disk Usage in the folder menus
            "duplicate_finder": True,  # Find Duplicate Files in the folder menus
            "quick_actions": True,  # type-specific action at the top of the file menu (archive, audio, video, text, image)
            "context_menu_style": "compact",  # "compact" groups rarely used actions into submenus
            "group_by": "none",
            "remember_open_with": False,
            "open_with_commands": [],  # saved custom Open With command lines
            "open_with": {},  # none, type, date, size, name
            "per_folder": {},
            "calculate_folder_sizes": True,
            "follow_symlinks": False,
            "single_click_select": True,
            "name_display": "expand",  # long names: expand | tooltip | wrap | middle (see ui/name_display.py)
            "name_tooltip": True,  # also show a tooltip with the full name for cut-off names
            "name_hover_delay_ms": 250,
            "hover_open": False,  # select the item under the pointer, open it with a single click (all views)
            "hover_select_mode": "single_click_only",  # "single_click_only", "always", "off"
            "hover_select_delay_ms": 180,
            "spring_loaded_enabled": True,
            "spring_loaded_delay_ms": 650,
            "generate_thumbnails": True,
            "quick_filter_enabled": True,
            "media_row_height": 180,
            "media_gap": 6,
            "media_corner_radius": 8,
            "media_video_card_width": 280,
            "media_show_duration": True,
            "media_show_dimensions": True,
            "media_section_headers": True,
            "media_video_hover_preview": True,
            "media_hover_delay_ms": 450,
            "remember_view_per_folder": True,
            "quick_filter_keep_on_navigate": False,
            "max_thumbnail_mb": 25,
        },
        "network": {
            "mount_root": "",  # empty = ~/.local/share/nookfm/mounts
            "sshfs_options": "",  # extra sshfs -o options, comma separated
            "remember_locations": True,
        },
        "git": {
            "show_badges": True,
            "show_branch": True,
            "diff_in_panel": True,
            "diff_context": 3,
            "log_limit": 50,  # commits shown in the Git manager history
            "confirm_discard": True,  # ask before throwing away working-tree changes
            "push_after_commit": False,  # the Git manager pushes right after a commit
            "clone_dir": "",  # empty = ~/Projects when it exists, otherwise home
            "known_repos": [],  # repositories the list remembers
        },
        "sidebars": {
            "left_visible": True,
            "downloader": True,  # Downloader section: paste a link, download audio or video
            "left_width": 190,
            "right_visible": True,
            "right_width": 290,
            "default_right_tab": "overview",  # "overview" or "activity"
            "visible_sections": [
                "places",
                "library",
                "bookmarks",
                "devices",
                "tags",
            ],
            "collapsed_sections": [],
            "section_order": ["places", "library", "favorites", "bookmarks", "devices", "tags", "custom"],
            "section_titles": {},
            "show_icons": True,
            "density": "comfortable",
            "rail_width": 40,  # px, 32-72, used by the icons-only rail
            "rail_icon_size": 18,  # px, 14-28
            "icons_only": False,  # Compact Rail: narrow icons-only left sidebar, names in tooltips
            "highlight_current": True,  # mark the sidebar place that matches the folder you are in
            "left_side": "left",
            "right_tabs": ["overview", "changes", "activity", "history"],
            "right_pinned_tab": "",
            "custom_shortcuts": [],
            "overview_shortcuts": [],
        },
        "inspector": {
            "section_order": [],  # Overview sections, top to bottom; empty = default order
            "hidden_sections": [],  # any of preview, title, actions, details, extra
            "preview_height": 240,  # px, tallest preview (80-900)
            "action_columns": 3,  # most button columns (1-6); fewer when the panel is narrow
            "actions": None,  # None = Open, Copy, Cut, Delete, Convert, Hashes, Props (+ pinned shortcuts)
            "show_add_button": True,  # the + button that opens the panel editor
        },
        "search": {
            "show_advanced": False,  # quick search hides filters until asked
            "fd_path": "",
            "rg_path": "",
            "default_scope": "current",  # "current", "home"
            "search_mode": "filename",  # "filename", "content", "both"
            "include_hidden": False,
            "case_sensitive": False,
            "use_regex": False,
            "exact_match": False,
            "exclusions": [".git", "node_modules", "__pycache__", ".cache"],
            "result_limit": 400,
            "debounce_ms": 220,
            "save_history": True,
            "history": [],
        },
        "opening": {
            "executables": "ask",  # "ask", "run", "run_in_terminal", "display"
            "offer_exec_bit": True,  # offer to chmod +x when a script or AppImage is not executable
            "remember_open_with": True,  # keep the app chosen in Open With for this file type
            "unknown_types": "ask",  # "ask" (Open With dialog) or "desktop" (let xdg-open try)
        },
        "icons": {
            "icon_style": "auto",  # "auto" (Nerd Font when installed), "nerd", "text"
            "pack": "MonoSlate-Dark",  # shipped pack by default; "builtin" for the drawn icons
            "pack_dir": "",  # empty = ~/.local/share/nookfm/icons
            "use_for_folders": True,
            "use_for_file_types": True,
            "use_custom_icons": True,  # per-path icons set from the context menu
            "custom": {},  # fallback store when gio metadata is unavailable
        },
        "terminal": {
            "panel": True,  # the embedded terminal under the file area
            "follow_directory": True,  # cd into the folder you navigate to
            "shell": "",  # empty means $SHELL, then bash, then sh
            "font_family": "",  # empty means the system monospace font
            "font_size": 10,
            "height": 220,
        },
        "batch": {
            "archive_format": "zip",  # preselected format on the Archive tab
            "keep_originals_after_convert": True,
        },
        "player": {
            "music_bar": True,  # the persistent bar under the file area
            "restore_on_start": True,  # bring back the last queue, paused
            "remember_queue": True,
            "shuffle": False,
            "repeat": "off",  # "off", "all", "one"
            "open_audio_in_bar": True,  # double-clicking a song plays it in the bar
            "last_track": "",
            "last_queue": [],
        },
        "media": {
            "autoplay": False,  # start video/audio playback as soon as a preview opens
            "quick_look_autoplay": False,
            "preview_video_engine": "ffmpeg",  # "ffmpeg" (frames through an ffmpeg pipe, light on the UI) or "qt" (QtMultimedia picture)
            "preview_fps": 20,  # picture rate of the preview (5 to 60); the sound is not affected
            "preview_width": 640,  # width in pixels ffmpeg scales preview frames to (240 to 1280)
            "preview_hwdecode": True,  # let ffmpeg use hardware decoding when the driver offers it
            "preview_mpv": False,  # the right-panel preview may use mpv (off: ffmpeg stills and QtMultimedia; Space preview never does)
            "mpv_session_cap": True,  # at most one audio and one video mpv session in the whole app, reused
            "stop_on_leave": True,  # stop preview playback when the panel is hidden, the tab changes or the window closes  # same, but only in the Space quick-look window
            "volume": 75,
            "muted": False,
            "loop": False,
            "video_backend": "auto",  # "auto" (mpv when installed), "mpv", "qt", "external"
            "prefer_mpv": True,  # use mpv for live playback when it is installed
            "subtitles_auto": True,  # load a subtitle file found beside the media
            "play_siblings": True,  # previous/next walk the other media in the folder
            "default_speed": 1.0,
        },
        "conversion": {
            "default_output_dir": "",  # empty = same as source
            "quality_preset": "balanced",  # "fast", "balanced", "high"
            "parallel_jobs": 1,  # conservative for i3-M 370
            "temp_dir": "",
            "naming_pattern": "{stem}_converted",
            "quick_naming_pattern": "{stem}",  # right-click Convert to: same name, new extension
            "collision_policy": "rename",  # "rename", "skip", "overwrite"
            "preserve_metadata": True,
            "preserve_originals": True,
        },
        "operations": {
            "worker_count": 2,  # conservative for dual-core i3-M 370
            "confirm_overwrite": True,
            "default_conflict_action": "ask",  # "ask", "skip", "replace", "rename"
            "use_trash": True,
            "history_retention_days": 30,
            "show_notifications": True,
        },
        "zoxide": {
            "enabled": True,
            "shortcut": "Ctrl+J",
            "track_visits": True,
            "max_results": 25,
        },
        "plugins": {
            "enabled_plugins": [],
            "disabled_plugins": [],
            "plugin_settings": {},
        },
        "shortcuts": copy.deepcopy(DEFAULT_SHORTCUTS),
        "advanced": {
            "log_level": "INFO",
            "thumbnail_cache_mb": 120,
            "directory_chunk_size": 500,
        },
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        elif key in result and isinstance(result[key], dict):
            # A section turned into something else (hand edit, bad import): keep the defaults for it.
            continue
        else:
            result[key] = copy.deepcopy(val)
    return result


_OLD_THEME_NAMES = {"Atlas Dark": "Hearth Dark", "Atlas Light": "Hearth Light"}


def _rename_old_theme_names(node: Any) -> bool:
    """Replace the pre-2.3.1 theme names (settings, saved layouts, preset backups). True when anything changed."""
    changed = False
    if isinstance(node, dict):
        for key, value in list(node.items()):
            if isinstance(value, str) and value in _OLD_THEME_NAMES:
                node[key] = _OLD_THEME_NAMES[value]
                changed = True
            elif isinstance(value, (dict, list)):
                changed = _rename_old_theme_names(value) or changed
    elif isinstance(node, list):
        for i, value in enumerate(node):
            if isinstance(value, str) and value in _OLD_THEME_NAMES:
                node[i] = _OLD_THEME_NAMES[value]
                changed = True
            elif isinstance(value, (dict, list)):
                changed = _rename_old_theme_names(value) or changed
    return changed


class ConfigManager:
    """Thread-safe JSON config loader/saver with atomic writes and live change events."""

    def __init__(self, paths: AppPaths, events: EventBus) -> None:
        self._paths = paths
        self._events = events
        self._data: dict[str, Any] = default_config()
        self._batch_depth = 0
        self._batch_dirty = False
        self._batch_keys: list[str] = []
        self.load()

    @property
    def batching(self) -> bool:
        """True while a batch() block is open: saves wait and listeners may defer heavy work."""
        return self._batch_depth > 0

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Group many set() calls: one disk write at the end and one config.batch_end event.

        Listeners still get each config.changed event, so nothing is missed, but the
        window can restyle once per batch instead of once per key.
        """
        self._batch_depth += 1
        try:
            yield
        finally:
            self._batch_depth -= 1
            if self._batch_depth == 0:
                keys, self._batch_keys = self._batch_keys, []
                if self._batch_dirty:
                    self._batch_dirty = False
                    self.save()
                self._events.emit("config.batch_end", {"keys": keys})

    @property
    def data(self) -> dict[str, Any]:
        return self._data

    def load(self) -> dict[str, Any]:
        self._paths.ensure_dirs()
        defaults = default_config()
        if not self._paths.config_file.is_file():
            self._data = defaults
            self.save()
            return self._data
        try:
            raw = json.loads(self._paths.config_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = _deep_merge(defaults, raw)
            else:
                self._data = defaults
        except Exception:
            logger.exception("Failed to read config file; falling back to defaults")
            self._data = defaults
        restored = False
        app = self._data.get("appearance")
        if isinstance(app, dict) and not app.get("layout_editor_restored"):
            elems = app.get("topbar_elements")
            if isinstance(elems, dict) and elems.get("layout_editor") is False:
                elems["layout_editor"] = True
            app["layout_editor_restored"] = True
            restored = True
        if _rename_old_theme_names(self._data) or restored:
            try:
                self.save()
            except Exception:
                logger.debug("Could not save renamed theme names", exc_info=True)
        return self._data

    def save(self) -> None:
        self._paths.ensure_dirs()
        from nookfm.core.rust_bridge import load_rust_core

        rs = load_rust_core()
        if rs is not None:
            payload = json.dumps(self._data, indent=2, sort_keys=False) + "\n"
            rs.atomic_write_text(str(self._paths.config_file), payload)
            return
        parent = self._paths.config_file.parent
        fd, tmp_name = tempfile.mkstemp(prefix=".config_", suffix=".json", dir=str(parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, indent=2, sort_keys=False)
                fh.write("\n")
            os.replace(tmp_name, self._paths.config_file)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def get(self, dotted_key: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted_key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    def set(self, dotted_key: str, value: Any, save: bool = True) -> None:
        parts = dotted_key.split(".")
        node = self._data
        for part in parts[:-1]:
            if part not in node or not isinstance(node[part], dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = value
        if self._batch_depth:
            self._batch_dirty = self._batch_dirty or save
            self._batch_keys.append(dotted_key)
        elif save:
            self.save()
        self._events.emit("config.changed", {"key": dotted_key, "value": value})

    def update_section(self, section: str, values: dict[str, Any], save: bool = True) -> None:
        if section not in self._data or not isinstance(self._data[section], dict):
            self._data[section] = {}
        self._data[section] = _deep_merge(self._data[section], values)
        if save:
            self.save()
        self._events.emit("config.changed", {"key": section, "value": self._data[section]})

    def reset_to_defaults(self) -> None:
        self._data = default_config()
        self.save()
        self._events.emit("config.reset", self._data)

    def export_to(self, target: Path) -> None:
        target.write_text(json.dumps(self._data, indent=2) + "\n", encoding="utf-8")

    def import_from(self, source: Path) -> None:
        raw = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Configuration file must contain a JSON object")
        self._data = _deep_merge(default_config(), raw)
        self.save()
        self._events.emit("config.imported", self._data)
