"""Ask about a name clash from whichever thread the file operation runs on."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal

from nookfm.filesystem.operations import ConflictAction
from nookfm.ui.dialogs.misc import ConflictDialog

PROMPT_TIMEOUT_SECONDS = 300


class ConflictPrompt(QObject):
    """A conflict resolver callable that shows the dialog on the GUI thread.

    Copy and move run on a worker thread, so the request is queued to the window
    and the worker waits for the answer. "Do this for all" is remembered here and
    short-circuits the rest of the operation.
    """

    requested = Signal(object, object)

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._parent = parent
        self._event = threading.Event()
        self._result = ConflictAction.CANCEL
        self._apply_all: ConflictAction | None = None
        self.asked = 0
        self.skipped = 0
        self.replaced = 0
        self.renamed = 0
        self.requested.connect(self._ask, Qt.ConnectionType.QueuedConnection)

    @property
    def answer_for_all(self) -> ConflictAction | None:
        return self._apply_all

    def __call__(self, src: Path, dst: Path) -> ConflictAction:
        if self._apply_all is not None:
            return self._record(self._apply_all)
        self.asked += 1
        self._event.clear()
        self.requested.emit(Path(src), Path(dst))
        if not self._event.wait(PROMPT_TIMEOUT_SECONDS):
            return ConflictAction.CANCEL
        return self._record(self._result)

    def _record(self, action: ConflictAction) -> ConflictAction:
        if action == ConflictAction.SKIP:
            self.skipped += 1
        elif action == ConflictAction.REPLACE:
            self.replaced += 1
        elif action == ConflictAction.RENAME:
            self.renamed += 1
        return action

    def _ask(self, src: Path, dst: Path) -> None:
        try:
            dlg = ConflictDialog(src, dst, self._parent)
            dlg.exec()
            self._result = dlg.action
            if dlg.apply_to_all:
                self._apply_all = dlg.action
        except Exception:
            self._result = ConflictAction.CANCEL
        finally:
            self._event.set()
