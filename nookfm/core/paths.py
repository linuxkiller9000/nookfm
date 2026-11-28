"""XDG paths, user directories, and NookFM state/config locations."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _xdg_dir(env_var: str, default_suffix: str) -> Path:
    raw = os.environ.get(env_var, "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / default_suffix


def parse_user_dirs(home: Path | None = None) -> dict[str, Path]:
    """Read ~/.config/user-dirs.dirs safely without spawning subprocesses."""
    base = home or Path.home()
    defaults = {
        "HOME": base,
        "DESKTOP": base / "Desktop",
        "DOCUMENTS": base / "Documents",
        "DOWNLOAD": base / "Downloads",
        "PICTURES": base / "Pictures",
        "MUSIC": base / "Music",
        "VIDEOS": base / "Videos",
    }
    config_file = _xdg_dir("XDG_CONFIG_HOME", ".config") / "user-dirs.dirs"
    if not config_file.is_file():
        return defaults

    try:
        content = config_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return defaults

    mapping = {
        "XDG_DESKTOP_DIR": "DESKTOP",
        "XDG_DOCUMENTS_DIR": "DOCUMENTS",
        "XDG_DOWNLOAD_DIR": "DOWNLOAD",
        "XDG_PICTURES_DIR": "PICTURES",
        "XDG_MUSIC_DIR": "MUSIC",
        "XDG_VIDEOS_DIR": "VIDEOS",
    }
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if key not in mapping:
            continue
        val = val.strip().strip('"').strip("'")
        val = val.replace("$HOME", str(base))
        if val.startswith("~"):
            val = str(Path(val).expanduser())
        defaults[mapping[key]] = Path(val)
    return defaults


@dataclass(frozen=True)
class AppPaths:
    """Resolved XDG-compliant directories used by NookFM."""

    config_dir: Path
    data_dir: Path
    cache_dir: Path
    state_dir: Path
    plugins_dir: Path
    themes_dir: Path
    thumbnails_dir: Path
    temp_dir: Path
    config_file: Path
    history_db: Path
    bookmarks_file: Path
    saved_searches_file: Path
    presets_file: Path
    session_file: Path
    recent_files_xbel: Path

    @classmethod
    def resolve(cls, base_override: Path | None = None) -> "AppPaths":
        portable_raw = os.environ.get("NOOKFM_PORTABLE_DIR", "").strip()
        effective_base = base_override or (Path(portable_raw).expanduser() if portable_raw else None)
        if effective_base is not None:
            config_dir = effective_base / "config"
            data_dir = effective_base / "data"
            cache_dir = effective_base / "cache"
            state_dir = effective_base / "state"
        else:
            config_dir = _xdg_dir("XDG_CONFIG_HOME", ".config") / "nookfm"
            data_dir = _xdg_dir("XDG_DATA_HOME", ".local/share") / "nookfm"
            cache_dir = _xdg_dir("XDG_CACHE_HOME", ".cache") / "nookfm"
            state_dir = _xdg_dir("XDG_STATE_HOME", ".local/state") / "nookfm"

        plugins_dir = data_dir / "plugins"
        themes_dir = config_dir / "themes"
        thumbnails_dir = cache_dir / "thumbnails"
        temp_dir = cache_dir / "tmp"
        recent_xbel = _xdg_dir("XDG_DATA_HOME", ".local/share") / "recently-used.xbel"

        return cls(
            config_dir=config_dir,
            data_dir=data_dir,
            cache_dir=cache_dir,
            state_dir=state_dir,
            plugins_dir=plugins_dir,
            themes_dir=themes_dir,
            thumbnails_dir=thumbnails_dir,
            temp_dir=temp_dir,
            config_file=config_dir / "config.json",
            history_db=state_dir / "nookfm.db",
            bookmarks_file=config_dir / "bookmarks.json",
            saved_searches_file=config_dir / "saved_searches.json",
            presets_file=config_dir / "conversion_presets.json",
            session_file=state_dir / "session.json",
            recent_files_xbel=recent_xbel,
        )

    def ensure_dirs(self) -> None:
        for path in (
            self.config_dir,
            self.data_dir,
            self.cache_dir,
            self.state_dir,
            self.plugins_dir,
            self.themes_dir,
            self.thumbnails_dir,
            self.temp_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
