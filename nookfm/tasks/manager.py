"""Bounded worker pool task manager for view-process."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable, Optional

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.tasks.history import TaskHistoryStore
from nookfm.tasks.models import TaskRecord, TaskStatus

logger = logging.getLogger(__name__)


class TaskCancelledError(Exception):
    """Raised inside worker functions when a task is cancelled."""


class TaskContext:
    """Execution handle passed to task callables for progress, pause, and cancellation."""

    def __init__(self, manager: "TaskManager", record: TaskRecord) -> None:
        self._manager = manager
        self.record = record
        self._cancel_event = threading.Event()
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._subprocesses: list[Any] = []
        self._lock = threading.Lock()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    @property
    def is_paused(self) -> bool:
        return not self._resume_event.is_set()

    def register_process(self, proc: Any) -> None:
        with self._lock:
            self._subprocesses.append(proc)

    def unregister_process(self, proc: Any) -> None:
        with self._lock:
            if proc in self._subprocesses:
                self._subprocesses.remove(proc)

    def check_cancelled(self) -> None:
        if self._cancel_event.is_set():
            raise TaskCancelledError("Operation cancelled by user")

    def wait_if_paused(self) -> None:
        while not self._resume_event.is_set():
            self.check_cancelled()
            self._resume_event.wait(0.15)
        self.check_cancelled()

    def set_progress(self, fraction: Optional[float], message: str = "") -> None:
        if fraction is not None:
            fraction = max(0.0, min(1.0, float(fraction)))
        self._manager._update_progress(self.record.task_id, fraction, message)

    def cancel(self) -> None:
        self._cancel_event.set()
        self._resume_event.set()
        with self._lock:
            procs = list(self._subprocesses)
        for proc in procs:
            try:
                proc.terminate()
            except Exception:
                pass

    def pause(self) -> None:
        self._resume_event.clear()

    def resume(self) -> None:
        self._resume_event.set()


TaskCallable = Callable[[TaskContext], Any]


class TaskManager:
    """Coordinates all NookFM background operations with conservative bounded pools."""

    def __init__(
        self,
        config: ConfigManager,
        events: EventBus,
        history: TaskHistoryStore,
    ) -> None:
        self._config = config
        self._events = events
        self._history = history
        self._lock = threading.RLock()

        workers = max(1, min(8, int(config.get("operations.worker_count", 2))))
        conv_workers = max(1, min(4, int(config.get("conversion.parallel_jobs", 1))))

        self._general_pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="nook-worker")
        self._convert_pool = ThreadPoolExecutor(max_workers=conv_workers, thread_name_prefix="nook-conv")

        self._tasks: dict[str, TaskRecord] = {}
        self._contexts: dict[str, TaskContext] = {}
        self._callables: dict[str, TaskCallable] = {}
        self._futures: dict[str, Future[Any]] = {}
        self._shutdown = False

        # Load persisted historical entries (read-only historical records)
        for rec in self._history.list_recent(limit=120):
            self._tasks[rec.task_id] = rec

    def submit(
        self,
        operation: str,
        title: str,
        fn: TaskCallable,
        *,
        source: str = "",
        destination: str = "",
        category: str = "general",
        cancellable: bool = True,
        pausable: bool = False,
        retryable: bool = True,
        indeterminate: bool = True,
        persist: bool = True,
        metadata: Optional[dict[str, Any]] = None,
        on_done: Optional[Callable[[TaskRecord, Any], None]] = None,
    ) -> TaskRecord:
        record = TaskRecord(
            operation=operation,
            title=title,
            source=source,
            destination=destination,
            category=category,
            status=TaskStatus.QUEUED,
            progress=None if indeterminate else 0.0,
            cancellable=cancellable,
            pausable=pausable,
            retryable=retryable,
            metadata=metadata or {},
        )
        ctx = TaskContext(self, record)
        with self._lock:
            if self._shutdown:
                record.status = TaskStatus.CANCELLED
                return record
            self._tasks[record.task_id] = record
            self._contexts[record.task_id] = ctx
            self._callables[record.task_id] = fn

        if persist:
            self._history.upsert(record)
        self._events.emit("task.added", record)

        pool = self._convert_pool if category == "convert" else self._general_pool

        def _runner() -> Any:
            with self._lock:
                if self._shutdown or ctx.is_cancelled:
                    record.status = TaskStatus.CANCELLED
                    record.finished_at = time.time()
                    if persist:
                        self._history.upsert(record)
                    if not self._shutdown:
                        self._events.emit("task.updated", record)
                    return None
                record.status = TaskStatus.RUNNING
                record.started_at = time.time()
            if persist:
                self._history.upsert(record)
            self._events.emit("task.updated", record)

            result = None
            try:
                result = fn(ctx)
                ctx.check_cancelled()
                with self._lock:
                    record.status = TaskStatus.COMPLETED
                    if record.progress is not None:
                        record.progress = 1.0
                    record.finished_at = time.time()
                    if not record.message:
                        record.message = "Completed"
            except TaskCancelledError:
                with self._lock:
                    record.status = TaskStatus.CANCELLED
                    record.finished_at = time.time()
                    record.message = "Cancelled"
            except Exception as exc:
                logger.exception("Task '%s' failed: %s", title, exc)
                with self._lock:
                    record.status = TaskStatus.FAILED
                    record.finished_at = time.time()
                    record.error = str(exc) or exc.__class__.__name__
            if persist:
                self._history.upsert(record)
            if self._shutdown:
                return result
            self._events.emit("task.updated", record)
            if on_done is not None and not self._shutdown:
                try:
                    on_done(record, result)
                except Exception:
                    logger.exception("on_done callback failed for task %s", record.task_id)
            return result

        try:
            fut = pool.submit(_runner)
            with self._lock:
                self._futures[record.task_id] = fut
        except RuntimeError:
            with self._lock:
                record.status = TaskStatus.CANCELLED
        return record

    def _update_progress(self, task_id: str, fraction: Optional[float], message: str) -> None:
        with self._lock:
            rec = self._tasks.get(task_id)
            if not rec:
                return
            rec.progress = fraction
            if message:
                rec.message = message
        self._events.emit("task.updated", rec)

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            rec = self._tasks.get(task_id)
            ctx = self._contexts.get(task_id)
        if not rec or not rec.cancellable or not rec.is_active:
            return False
        if ctx:
            ctx.cancel()
        if rec.status == TaskStatus.QUEUED:
            rec.status = TaskStatus.CANCELLED
            rec.finished_at = time.time()
            rec.message = "Cancelled"
            self._history.upsert(rec)
            self._events.emit("task.updated", rec)
        return True

    def pause_task(self, task_id: str) -> bool:
        with self._lock:
            rec = self._tasks.get(task_id)
            ctx = self._contexts.get(task_id)
        if not rec or not rec.pausable or rec.status != TaskStatus.RUNNING or not ctx:
            return False
        ctx.pause()
        rec.status = TaskStatus.PAUSED
        self._events.emit("task.updated", rec)
        return True

    def resume_task(self, task_id: str) -> bool:
        with self._lock:
            rec = self._tasks.get(task_id)
            ctx = self._contexts.get(task_id)
        if not rec or rec.status != TaskStatus.PAUSED or not ctx:
            return False
        ctx.resume()
        rec.status = TaskStatus.RUNNING
        self._events.emit("task.updated", rec)
        return True

    def retry_task(self, task_id: str) -> Optional[TaskRecord]:
        with self._lock:
            rec = self._tasks.get(task_id)
            fn = self._callables.get(task_id)
        if not rec or not fn or rec.is_active:
            return None
        return self.submit(
            operation=rec.operation,
            title=rec.title,
            fn=fn,
            source=rec.source,
            destination=rec.destination,
            category=rec.category,
            cancellable=rec.cancellable,
            pausable=rec.pausable,
            retryable=rec.retryable,
            indeterminate=rec.progress is None,
            metadata=dict(rec.metadata),
        )

    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self) -> list[TaskRecord]:
        with self._lock:
            items = list(self._tasks.values())
        items.sort(key=lambda t: t.created_at, reverse=True)
        return items

    def active_tasks(self) -> list[TaskRecord]:
        return [t for t in self.list_tasks() if t.is_active]

    def history_tasks(self) -> list[TaskRecord]:
        return [t for t in self.list_tasks() if not t.is_active]

    def clear_completed(self) -> None:
        with self._lock:
            to_del = [tid for tid, t in self._tasks.items() if not t.is_active]
            for tid in to_del:
                self._tasks.pop(tid, None)
                self._contexts.pop(tid, None)
                self._callables.pop(tid, None)
                self._futures.pop(tid, None)
        self._history.clear_completed()
        self._events.emit("task.cleared", None)

    def wait_all(self, timeout: Optional[float] = None) -> None:
        with self._lock:
            futures = list(self._futures.values())
        for fut in futures:
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass

    def shutdown(self) -> None:
        with self._lock:
            self._shutdown = True
            contexts = list(self._contexts.values())
        for ctx in contexts:
            ctx.cancel()
        self._general_pool.shutdown(wait=False, cancel_futures=True)
        self._convert_pool.shutdown(wait=False, cancel_futures=True)
