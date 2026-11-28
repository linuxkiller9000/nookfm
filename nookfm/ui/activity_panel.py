"""Integrated view-process Activity Panel inside the Right Inspector Sidebar."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.design.components import NiceEmptyState
from nookfm.tasks.models import TaskRecord, TaskStatus
from nookfm.ui.qt_safety import is_qt_valid, mark_alive, mark_destroyed, safe_emit
from nookfm.ui.glyphs import glyph


class _TaskCard(QFrame):
    reveal_requested = Signal(Path)

    def __init__(self, core: NookCoreApp, record: TaskRecord, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._core = core
        self.task_id = record.task_id

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self._title = QLabel(record.title)
        self._title.setStyleSheet("font-weight: 600;")
        self._title.setWordWrap(True)
        self._status = QLabel(record.status.value.upper())
        self._status.setObjectName("MutedLabel")
        self._status.setStyleSheet("font-size: 8pt; font-weight: 700;")
        top.addWidget(self._title, 1)
        top.addWidget(self._status)
        lay.addLayout(top)

        self._sub = QLabel("")
        self._sub.setObjectName("SecondaryLabel")
        self._sub.setWordWrap(True)
        self._sub.setStyleSheet("font-size: 8.5pt;")
        lay.addWidget(self._sub)

        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(7)
        lay.addWidget(self._bar)

        self._err = QLabel("")
        self._err.setObjectName("DangerLabel")
        self._err.setWordWrap(True)
        self._err.setStyleSheet("font-size: 8.5pt;")
        self._err.hide()
        lay.addWidget(self._err)

        btns = QHBoxLayout()
        btns.setSpacing(4)
        self._btn_pause = QPushButton("Pause")
        self._btn_cancel = QPushButton("Cancel")
        self._btn_retry = QPushButton("Retry")
        self._btn_open = QPushButton("Open Dest")
        self._btn_details = QPushButton("Details")
        for b in (self._btn_pause, self._btn_cancel, self._btn_retry, self._btn_open, self._btn_details):
            b.setObjectName("GhostButton")
            b.setStyleSheet("font-size: 8pt; padding: 2px 6px;")
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

        self._btn_pause.clicked.connect(self._toggle_pause)
        self._btn_cancel.clicked.connect(lambda: self._core.tasks.cancel_task(self.task_id))
        self._btn_retry.clicked.connect(lambda: self._core.tasks.retry_task(self.task_id))
        self._btn_open.clicked.connect(self._open_dest)
        self._btn_details.clicked.connect(self._show_details)

        self.update_from_record(record)

    def update_from_record(self, rec: TaskRecord) -> None:
        self._status.setText(rec.status.value.upper())
        elapsed = f"{rec.elapsed_seconds:.1f}s"
        msg = rec.message or rec.operation
        self._sub.setText(f"{msg} · {elapsed}")

        if rec.is_active:
            self._bar.show()
            if rec.progress is None:
                # Honest indeterminate indicator
                self._bar.setRange(0, 0)
            else:
                self._bar.setRange(0, 100)
                self._bar.setValue(int(rec.progress * 100))
        else:
            self._bar.hide()

        if rec.error:
            self._err.setText(rec.error)
            self._err.show()
        else:
            self._err.hide()

        self._btn_pause.setVisible(rec.pausable and rec.status in (TaskStatus.RUNNING, TaskStatus.PAUSED))
        self._btn_pause.setText("Resume" if rec.status == TaskStatus.PAUSED else "Pause")
        self._btn_cancel.setVisible(rec.cancellable and rec.is_active)
        self._btn_retry.setVisible(rec.retryable and rec.status in (TaskStatus.FAILED, TaskStatus.CANCELLED))
        self._btn_open.setVisible(bool(rec.destination) and rec.status == TaskStatus.COMPLETED)

    def _toggle_pause(self) -> None:
        rec = self._core.tasks.get_task(self.task_id)
        if not rec:
            return
        if rec.status == TaskStatus.PAUSED:
            self._core.tasks.resume_task(self.task_id)
        else:
            self._core.tasks.pause_task(self.task_id)

    def _open_dest(self) -> None:
        rec = self._core.tasks.get_task(self.task_id)
        if not rec or not rec.destination:
            return
        p = Path(rec.destination)
        target = p if p.is_dir() else p.parent
        if target.is_dir():
            self.reveal_requested.emit(target)

    def _show_details(self) -> None:
        rec = self._core.tasks.get_task(self.task_id)
        if not rec:
            return
        text = (
            f"Operation: {rec.operation}\n"
            f"Title: {rec.title}\n"
            f"Status: {rec.status.value}\n"
            f"Source: {rec.source or '—'}\n"
            f"Destination: {rec.destination or '—'}\n"
            f"Elapsed: {rec.elapsed_seconds:.2f}s\n"
            f"Message: {rec.message or '—'}\n"
            f"Error: {rec.error or 'None'}"
        )
        QMessageBox.information(self, "Task Details", text)


class ActivityPanel(QWidget):
    """Persistent right-sidebar task monitor ('activity') or past task history ('history')."""

    navigate_requested = Signal(Path)
    _tasks_changed = Signal()

    def __init__(self, core: NookCoreApp, mode: str = "activity", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self._core = core
        self._mode = mode  # "activity" (live active only) or "history" (completed/failed/cancelled)
        self._cards: dict[str, _TaskCard] = {}
        self._unsubs: list = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        header = QHBoxLayout()
        default_msg = "No active tasks" if mode == "activity" else "No task history"
        self._summary = QLabel(default_msg)
        self._summary.setObjectName("SecondaryLabel")
        header.addWidget(self._summary, 1)

        if mode == "history":
            btn_clear = QPushButton("Clear History")
            btn_clear.setObjectName("GhostButton")
            btn_clear.clicked.connect(self._core.tasks.clear_completed)
            header.addWidget(btn_clear)
        lay.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        lay.addWidget(scroll, 1)

        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(6)
        if mode == "activity":
            self._empty = NiceEmptyState(
                glyph("bolt"),
                "Nothing running right now",
                "Active file moves, copies, conversions, extractions, and hashes appear here.",
            )
        else:
            self._empty = NiceEmptyState(
                glyph("history"),
                "No task history",
                "Completed, failed, and cancelled operations appear here.",
            )
        self._list_layout.addWidget(self._empty)
        self._list_layout.addStretch(1)
        scroll.setWidget(self._list_host)

        # Zero-idle-CPU refresh: timer ticks only while active tasks exist
        self._dirty = True
        self._timer = QTimer(self)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._refresh_if_dirty)

        self._tasks_changed.connect(self._mark_dirty)
        self._unsubs.append(core.events.subscribe("task.added", lambda *_: safe_emit(self, self._tasks_changed)))
        self._unsubs.append(core.events.subscribe("task.updated", lambda *_: safe_emit(self, self._tasks_changed)))
        self._unsubs.append(core.events.subscribe("task.cleared", lambda *_: safe_emit(self, self._tasks_changed)))
        self.destroyed.connect(self.cleanup)
        self._refresh_if_dirty()

    def cleanup(self) -> None:
        mark_destroyed(self)
        try:
            self._timer.stop()
        except Exception:
            pass
        for unsub in list(self._unsubs):
            try:
                unsub()
            except Exception:
                pass
        self._unsubs.clear()

    def _mark_dirty(self) -> None:
        if not is_qt_valid(self):
            return
        self._dirty = True
        if not self._timer.isActive():
            self._timer.start()

    def _refresh_if_dirty(self) -> None:
        has_active = bool(self._core.tasks.active_tasks())
        if not self._dirty and not (has_active and self._mode == "activity"):
            self._timer.stop()
            return
        self._dirty = False

        if self._mode == "activity":
            tasks = self._core.tasks.active_tasks()
            self._summary.setText(f"{len(tasks)} active" if tasks else "Idle · 0 active")
        else:
            tasks = self._core.tasks.history_tasks()[:80]
            self._summary.setText(f"{len(tasks)} past item(s)" if tasks else "No history")

        self._empty.setVisible(len(tasks) == 0)

        keep_ids = {t.task_id for t in tasks}
        for tid in list(self._cards.keys()):
            if tid not in keep_ids:
                card = self._cards.pop(tid)
                self._list_layout.removeWidget(card)
                card.deleteLater()

        # Reorder/insert top-down
        for idx, rec in enumerate(tasks):
            card = self._cards.get(rec.task_id)
            if card is None:
                card = _TaskCard(self._core, rec, self._list_host)
                card.reveal_requested.connect(self.navigate_requested.emit)
                self._cards[rec.task_id] = card
                self._list_layout.insertWidget(idx, card)
            else:
                card.update_from_record(rec)

        if not has_active or self._mode != "activity":
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start()
