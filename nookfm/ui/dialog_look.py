"""One tiny application event filter that styles dialogs for their look on show.

Kept as its own QObject so the rest of the window's eventFilter never runs for
application-wide traffic: the check here is one event-type comparison per event.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QDialog


class DialogLookFilter(QObject):
    def __init__(self, config: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config

    def eventFilter(self, watched: QObject, event) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog):
            if not watched.property("_nookfm_dialog_look"):
                watched.setProperty("_nookfm_dialog_look", True)
                from nookfm.design.parts import apply_dialog_look

                apply_dialog_look(self._config, watched)
        return False


def install_dialog_look_filter(app: Any, config: Any) -> DialogLookFilter:
    """Install the filter and return it; the caller keeps the reference alive."""
    filt = DialogLookFilter(config, parent=app)
    app.installEventFilter(filt)
    return filt
