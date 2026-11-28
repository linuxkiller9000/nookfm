"""view-process — Shared task management and persistent SQLite history."""

from __future__ import annotations

from nookfm.tasks.history import TaskHistoryStore
from nookfm.tasks.manager import TaskContext, TaskManager
from nookfm.tasks.models import TaskRecord, TaskStatus

__all__ = [
    "TaskContext",
    "TaskHistoryStore",
    "TaskManager",
    "TaskRecord",
    "TaskStatus",
]
