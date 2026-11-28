"""SQLite-backed persistent history store for view-process."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from nookfm.tasks.models import TaskRecord, TaskStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS task_history (
    task_id TEXT PRIMARY KEY,
    operation TEXT NOT NULL,
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    destination TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'general',
    status TEXT NOT NULL,
    progress REAL,
    message TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_task_history_created ON task_history(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_task_history_category ON task_history(category);
"""


class TaskHistoryStore:
    """Lightweight SQLite store keeping operation & conversion history across restarts."""

    def __init__(self, db_path: Path, retention_days: int = 30) -> None:
        self._db_path = db_path
        self._retention_days = retention_days
        self._lock = threading.RLock()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self.prune_old()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(_SCHEMA)

    def upsert(self, task: TaskRecord) -> None:
        # Store compact metadata only (cap string sizes to prevent DB bloat)
        compact_meta = {
            k: v
            for k, v in task.metadata.items()
            if isinstance(v, (str, int, float, bool)) and len(str(v)) <= 512
        }
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO task_history (
                    task_id, operation, title, source, destination, category,
                    status, progress, message, error, created_at, started_at,
                    finished_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    status=excluded.status,
                    progress=excluded.progress,
                    message=excluded.message,
                    error=excluded.error,
                    started_at=excluded.started_at,
                    finished_at=excluded.finished_at,
                    metadata_json=excluded.metadata_json
                """,
                (
                    task.task_id,
                    task.operation,
                    task.title[:240],
                    task.source[:1024],
                    task.destination[:1024],
                    task.category,
                    task.status.value,
                    task.progress,
                    task.message[:512],
                    task.error[:1024],
                    task.created_at,
                    task.started_at,
                    task.finished_at,
                    json.dumps(compact_meta),
                ),
            )

    def list_recent(self, limit: int = 120, category: Optional[str] = None) -> list[TaskRecord]:
        with self._lock, self._connect() as conn:
            if category:
                rows = conn.execute(
                    "SELECT * FROM task_history WHERE category = ? ORDER BY created_at DESC LIMIT ?",
                    (category, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM task_history ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        records: list[TaskRecord] = []
        for row in rows:
            try:
                status = TaskStatus(row["status"])
            except ValueError:
                status = TaskStatus.FAILED
            # Any task left active from an abrupt crash is marked failed/interrupted
            if status in (TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.PAUSED):
                status = TaskStatus.FAILED
            try:
                meta = json.loads(row["metadata_json"] or "{}")
            except json.JSONDecodeError:
                meta = {}
            records.append(
                TaskRecord(
                    task_id=row["task_id"],
                    operation=row["operation"],
                    title=row["title"],
                    source=row["source"],
                    destination=row["destination"],
                    category=row["category"],
                    status=status,
                    progress=row["progress"],
                    message=row["message"],
                    error=row["error"] or ("Interrupted by previous exit" if status == TaskStatus.FAILED and row["status"] in ("queued", "running", "paused") else ""),
                    created_at=row["created_at"],
                    started_at=row["started_at"],
                    finished_at=row["finished_at"],
                    cancellable=False,
                    pausable=False,
                    retryable=False,
                    metadata=meta,
                )
            )
        return records

    def clear_completed(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM task_history WHERE status IN (?, ?, ?)",
                (TaskStatus.COMPLETED.value, TaskStatus.FAILED.value, TaskStatus.CANCELLED.value),
            )
            return cur.rowcount

    def prune_old(self) -> int:
        if self._retention_days <= 0:
            return 0
        cutoff = time.time() - (self._retention_days * 86400)
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM task_history WHERE created_at < ?", (cutoff,))
            return cur.rowcount
