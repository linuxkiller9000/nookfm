"""First-class zoxide integration using zoxide's native database and CLI."""

from __future__ import annotations

import logging
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from nookfm.core.config import ConfigManager

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ZoxideEntry:
    path: Path
    score: float = 0.0


class ZoxideService:
    """Interfaces cleanly with zoxide without duplicating its ranking database."""

    def __init__(self, config: ConfigManager) -> None:
        self._config = config
        self._last_recorded_path: Optional[Path] = None
        self._last_recorded_time: float = 0.0
        self._cached_entries: list[ZoxideEntry] = []

    def binary_path(self) -> Optional[str]:
        return shutil.which("zoxide")

    def is_available(self) -> bool:
        return self.binary_path() is not None

    def is_enabled(self) -> bool:
        return bool(self._config.get("zoxide.enabled", True)) and self.is_available()

    def record_visit(self, directory: Path) -> bool:
        """Record a directory visit without excessive subprocess calls."""
        if not self.is_enabled() or not bool(self._config.get("zoxide.track_visits", True)):
            return False
        if not directory.is_dir():
            return False
        now = time.monotonic()
        if self._last_recorded_path == directory and (now - self._last_recorded_time) < 10.0:
            return False
        exe = self.binary_path()
        if not exe:
            return False
        try:
            subprocess.Popen(
                [exe, "add", str(directory)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._last_recorded_path = directory
            self._last_recorded_time = now
            return True
        except OSError:
            return False

    def list_entries(self, query: str = "", limit: Optional[int] = None) -> list[ZoxideEntry]:
        """Query zoxide's native database with scores."""
        if not self.is_enabled():
            return []
        exe = self.binary_path()
        if not exe:
            return []
        max_items = limit or int(self._config.get("zoxide.max_results", 25))
        args = [exe, "query", "-ls"]
        terms = [t for t in query.strip().split() if t]
        args.extend(terms)
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=2.5, check=False)
        except Exception:
            return []
        if proc.returncode != 0:
            return []

        entries: list[ZoxideEntry] = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) == 2:
                try:
                    score = float(parts[0])
                    p = Path(parts[1].strip())
                except ValueError:
                    score = 0.0
                    p = Path(line)
            else:
                score = 0.0
                p = Path(line)
            if p.is_dir():
                entries.append(ZoxideEntry(path=p, score=score))
            if len(entries) >= max_items:
                break
        if not query.strip():
            self._cached_entries = entries
        return entries

    def query_best(self, terms: str) -> Optional[Path]:
        if not self.is_enabled():
            return None
        exe = self.binary_path()
        if not exe:
            return None
        split_terms = [t for t in terms.strip().split() if t]
        if not split_terms:
            return None
        try:
            proc = subprocess.run([exe, "query", *split_terms], capture_output=True, text=True, timeout=2.0, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                candidate = Path(proc.stdout.strip().splitlines()[0])
                if candidate.is_dir():
                    return candidate
        except Exception:
            pass
        return None
