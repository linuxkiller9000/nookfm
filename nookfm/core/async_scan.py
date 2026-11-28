"""Background directory listing.

Reading a big folder on a slow disk used to block the UI thread, which is exactly
where a file manager feels heavy. Scans now run on a small pool and come back
through Qt signals; a newer navigation in the same pane cancels the older result.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from nookfm.filesystem.browser import DirectoryBrowser, FileEntry

logger = logging.getLogger(__name__)


class _ScanSignals(QObject):
    finished = Signal(str, int, str, list)  # pane key, generation, path, entries
    failed = Signal(str, int, str, str)  # pane key, generation, path, message


class _ScanTask(QRunnable):
    def __init__(
        self,
        key: str,
        generation: int,
        path: Path,
        browser: DirectoryBrowser,
        options: dict[str, Any],
        signals: _ScanSignals,
    ) -> None:
        super().__init__()
        self._key = key
        self._generation = generation
        self._path = path
        self._browser = browser
        self._options = options
        self._signals = signals
        self.setAutoDelete(True)

    def run(self) -> None:  # noqa: D401 - QRunnable entry point
        try:
            entries = self._browser.list_directory(self._path, **self._options)
        except OSError as exc:
            self._signals.failed.emit(self._key, self._generation, str(self._path), str(exc))
        except Exception as exc:  # noqa: BLE001 - never let a worker die silently
            logger.exception("Directory scan failed for %s", self._path)
            self._signals.failed.emit(self._key, self._generation, str(self._path), str(exc))
        else:
            self._signals.finished.emit(self._key, self._generation, str(self._path), entries)


class DirectoryScanner(QObject):
    """One small pool per window; results are filtered by pane and generation."""

    finished = Signal(str, str, list)  # pane key, path, entries
    failed = Signal(str, str, str)  # pane key, path, message

    def __init__(self, browser: DirectoryBrowser, parent: Optional[QObject] = None, max_threads: int = 2) -> None:
        super().__init__(parent)
        self._browser = browser
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(1, max_threads))
        self._generations: dict[str, int] = {}
        self._signals = _ScanSignals(self)
        self._signals.finished.connect(self._on_finished)
        self._signals.failed.connect(self._on_failed)

    def submit(self, key: str, path: Path, **options: Any) -> int:
        generation = self._generations.get(key, 0) + 1
        self._generations[key] = generation
        self._pool.start(_ScanTask(key, generation, path, self._browser, options, self._signals))
        return generation

    def _is_current(self, key: str, generation: int) -> bool:
        return self._generations.get(key) == generation

    def _on_finished(self, key: str, generation: int, path: str, entries: list) -> None:
        if self._is_current(key, generation):
            self.finished.emit(key, path, entries)

    def _on_failed(self, key: str, generation: int, path: str, message: str) -> None:
        if self._is_current(key, generation):
            self.failed.emit(key, path, message)

    def shutdown(self) -> None:
        self._pool.clear()
        self._pool.waitForDone(1500)
