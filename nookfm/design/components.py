"""Reusable nice-l Qt UI primitives."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class NiceSectionHeader(QWidget):
    """Collapsible or static uppercase section header for sidebars and inspector."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 2)
        self.label = QLabel(title.upper())
        self.label.setObjectName("SectionHeader")
        layout.addWidget(self.label)
        layout.addStretch(1)


class NiceCard(QFrame):
    """Subtle bordered surface container."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")


class NiceEmptyState(QWidget):
    """Clean empty-state panel with icon glyph, title, subtitle, and optional action."""

    def __init__(
        self,
        icon_text: str,
        title: str,
        subtitle: str = "",
        action_label: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)

        self.icon_label = QLabel(icon_text)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet("font-size: 26pt;")

        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("font-weight: 600; font-size: 11pt;")

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("MutedLabel")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self.icon_label)
        layout.addWidget(self.title_label)
        if subtitle:
            layout.addWidget(self.subtitle_label)

        self.action_button: QPushButton | None = None
        if action_label:
            self.action_button = QPushButton(action_label)
            self.action_button.setObjectName("PrimaryButton")
            layout.addWidget(self.action_button, alignment=Qt.AlignmentFlag.AlignCenter)


class NiceToast(QFrame):
    """Non-blocking inline notification banner inside the main window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._action_btn = QPushButton("")
        self._action_btn.setObjectName("GhostButton")
        self._action_btn.hide()
        self._action_btn.clicked.connect(self._run_action)
        self._close_btn = QPushButton("Dismiss")
        self._close_btn.setObjectName("GhostButton")
        self._close_btn.clicked.connect(self.hide)
        layout.addWidget(self._label, 1)
        layout.addWidget(self._action_btn)
        layout.addWidget(self._close_btn)
        self._action = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    # Set by the shortcut layer; a toast raised within this window of a key press
    # names the key too ("Moved to Trash (Delete)"). Off unless the setting is on.
    shortcut_hint_enabled: bool = False
    _last_key: str = ""
    _last_key_at: float = 0.0

    def note_shortcut(self, seq: str) -> None:
        import time

        self._last_key = str(seq)
        self._last_key_at = time.monotonic()

    def _hint_suffix(self) -> str:
        import time

        if self.shortcut_hint_enabled and self._last_key and time.monotonic() - self._last_key_at < 0.6:
            return f" ({self._last_key})"
        return ""

    def show_message(
        self,
        text: str,
        level: str = "info",
        duration_ms: int = 4200,
        action_label: str = "",
        action=None,
    ) -> None:
        prefix = {"error": "Error: ", "warning": "Notice: ", "success": "Done: "}.get(level, "")
        self._label.setText(f"{prefix}{text}{self._hint_suffix()}")
        self._action = action
        if action_label and action is not None:
            self._action_btn.setText(action_label)
            self._action_btn.show()
        else:
            self._action_btn.hide()
        self.show()
        self.raise_()
        if duration_ms > 0:
            self._timer.start(duration_ms)

    def _run_action(self) -> None:
        action = self._action
        self.hide()
        if callable(action):
            action()
