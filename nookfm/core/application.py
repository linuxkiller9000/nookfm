"""NookFM headless application container tying together all core services."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from nookfm.conversion.manager import ConversionManager
from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths, parse_user_dirs
from nookfm.core.services import ServiceRegistry
from nookfm.core.undo import UndoStack
from nookfm.git.status import GitStatusService
from nookfm.design.themes import ThemeManager
from nookfm.filesystem.browser import DirectoryBrowser
from nookfm.filesystem.clipboard import ClipboardService
from nookfm.filesystem.mime import MimeService
from nookfm.filesystem.mounts import MountService
from nookfm.filesystem.operations import FileOperationsService
from nookfm.filesystem.trash import TrashService
from nookfm.navigation.bookmarks import BookmarkService
from nookfm.navigation.zoxide import ZoxideService
from nookfm.plugins.manager import PluginManager
from nookfm.previews.manager import PreviewManager
from nookfm.previews.thumbnails import ThumbnailCache
from nookfm.search.engine import SSearchEngine
from nookfm.tasks.history import TaskHistoryStore
from nookfm.tasks.manager import TaskManager


class NookCoreApp:
    """Initializes and owns all NookFM non-GUI services cleanly."""

    def __init__(self, base_dir_override: Optional[Path] = None, load_plugins: bool = True) -> None:
        self.paths = AppPaths.resolve(base_override=base_dir_override)
        self.paths.ensure_dirs()
        self.user_dirs = parse_user_dirs()
        self.events = EventBus()
        self.config = ConfigManager(self.paths, self.events)
        self._configure_logging()

        self.themes = ThemeManager(self.config, self.events)
        self.task_history = TaskHistoryStore(
            self.paths.history_db,
            retention_days=int(self.config.get("operations.history_retention_days", 30)),
        )
        self.tasks = TaskManager(self.config, self.events, self.task_history)

        self.mime = MimeService()
        self.browser = DirectoryBrowser(self.mime)
        self.trash = TrashService(
            trash_root=(base_dir_override / "trash") if base_dir_override is not None else None
        )
        self.operations = FileOperationsService(self.trash)
        self.undo = UndoStack(self.trash)
        self.clipboard = ClipboardService()
        self.mounts = MountService()
        self.git = GitStatusService()

        self.bookmarks = BookmarkService(self.paths, self.events)
        self.zoxide = ZoxideService(self.config)
        self.search = SSearchEngine(self.paths, self.config)

        try:
            from nookfm.ui.glyphs import apply_from_config as _apply_glyph_style

            _apply_glyph_style(self.config)
        except Exception:
            pass
        try:
            from nookfm.ui.icons import apply_from_config as _apply_icons

            _apply_icons(self.config)
        except Exception:  # icons must never stop the app from starting
            pass

        self.thumbnails = ThumbnailCache(self.paths, self.config)
        self.previews = PreviewManager(self.browser, self.thumbnails, self.config)
        self.conversions = ConversionManager(self.paths, self.config, self.events, self.tasks)

        self.registry = ServiceRegistry(paths=self.paths, events=self.events, config=self.config)
        self.plugins = PluginManager(self)
        if load_plugins:
            self.plugins.discover_and_load()

    def _configure_logging(self) -> None:
        level_name = str(self.config.get("advanced.log_level", "INFO")).upper()
        level = getattr(logging, level_name, logging.INFO)
        logging.basicConfig(
            level=level,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )

    def save_session(
        self,
        tab_paths: list[Path],
        active_index: int,
        *,
        split_enabled: bool = False,
        split_orientation: str = "horizontal",
        secondary_path: Optional[Path] = None,
        active_pane: str = "primary",
    ) -> None:
        payload = {
            "tabs": [str(p) for p in tab_paths],
            "active_index": active_index,
            "split_enabled": bool(split_enabled),
            "split_orientation": str(split_orientation or "horizontal"),
            "secondary_path": str(secondary_path) if secondary_path is not None else "",
            "active_pane": str(active_pane or "primary"),
        }
        self.paths.session_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.session_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def load_session(self) -> tuple[list[Path], int]:
        if not self.config.get("general.restore_session", True) or not self.paths.session_file.is_file():
            return [], 0
        try:
            raw = json.loads(self.paths.session_file.read_text(encoding="utf-8"))
            tabs = [Path(p) for p in raw.get("tabs", []) if Path(p).is_dir()]
            idx = int(raw.get("active_index", 0))
            return tabs, max(0, min(idx, len(tabs) - 1)) if tabs else 0
        except Exception:
            return [], 0

    def load_split_state(self) -> tuple[bool, str, Optional[Path], str]:
        """Load persisted Split View state cleanly with safe fallbacks."""
        default_orient = str(self.config.get("appearance.split_orientation", "horizontal") or "horizontal")
        if (
            not self.config.get("general.restore_session", True)
            or not self.config.get("general.restore_split_state", True)
            or not self.paths.session_file.is_file()
        ):
            return False, default_orient, None, "primary"
        try:
            raw = json.loads(self.paths.session_file.read_text(encoding="utf-8"))
            enabled = bool(raw.get("split_enabled", False))
            orient = str(raw.get("split_orientation", default_orient) or default_orient)
            if orient not in ("horizontal", "vertical"):
                orient = default_orient if default_orient in ("horizontal", "vertical") else "horizontal"
            sec_raw = str(raw.get("secondary_path", "") or "").strip()
            sec_path = Path(sec_raw) if sec_raw and Path(sec_raw).is_dir() else None
            active_pane = str(raw.get("active_pane", "primary") or "primary")
            if active_pane not in ("primary", "secondary"):
                active_pane = "primary"
            return enabled, orient, sec_path, active_pane
        except Exception:
            return False, default_orient, None, "primary"

    def shutdown(self) -> None:
        self.tasks.shutdown()
        try:
            self.git.shutdown()
        except Exception:  # noqa: BLE001 - shutdown must never raise
            pass
