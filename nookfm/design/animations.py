"""Lightweight Qt animation helpers for nice-l (CPU-friendly, zero GPU requirement)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from nookfm.design.tokens import AnimationTokens


def animate_max_width(
    widget: QWidget,
    target_width: int,
    anim_tokens: AnimationTokens,
    on_finished: Optional[object] = None,
) -> Optional[QPropertyAnimation]:
    """Smoothly animate a panel width without allocating offscreen GPU surfaces."""
    if anim_tokens.reduced_motion or anim_tokens.normal_ms <= 0:
        widget.setMaximumWidth(target_width)
        widget.setMinimumWidth(target_width if target_width > 0 else 0)
        if callable(on_finished):
            on_finished()
        return None

    anim = QPropertyAnimation(widget, b"maximumWidth", widget)
    anim.setDuration(anim_tokens.normal_ms)
    anim.setStartValue(widget.width())
    anim.setEndValue(target_width)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    if callable(on_finished):
        anim.finished.connect(on_finished)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


def fade_in_widget(widget: QWidget, anim_tokens: AnimationTokens) -> None:
    """Subtle opacity fade-in for dialogs, previews, and toast banners."""
    if anim_tokens.reduced_motion or anim_tokens.fast_ms <= 0:
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(anim_tokens.fast_ms)
    anim.setStartValue(0.25)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutQuad)

    def _cleanup() -> None:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)

    anim.finished.connect(_cleanup)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
