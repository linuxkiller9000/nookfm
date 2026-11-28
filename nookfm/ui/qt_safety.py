"""Qt6 & Wayland lifecycle safety helpers (destroyed-object guards, safe signal emission, Wayland focus cleanup)."""

from __future__ import annotations

from typing import Any


def is_qt_valid(obj: Any) -> bool:
    """Return True if a QObject/widget Python wrapper and underlying C++ instance are both alive."""
    if obj is None:
        return False
    if getattr(obj, "_nook_destroyed", False):
        return False
    try:
        import shiboken6  # type: ignore[import-not-found]

        if not shiboken6.isValid(obj):
            return False
    except Exception:
        pass
    return True


def mark_alive(qobj: Any) -> None:
    """Attach a destroyed-lifecycle flag to a QObject so worker callbacks can bail out safely."""
    if getattr(qobj, "_nook_alive_marked", False):
        return
    qobj._nook_destroyed = False
    qobj._nook_alive_marked = True
    try:
        def _on_destroyed(*_args: Any) -> None:
            try:
                qobj._nook_destroyed = True
            except Exception:
                pass

        qobj.destroyed.connect(_on_destroyed)
    except Exception:
        pass


def mark_destroyed(qobj: Any) -> None:
    """Explicitly mark a QObject as tearing down prior to close/delete."""
    try:
        qobj._nook_destroyed = True
    except Exception:
        pass


def safe_emit(qobj: Any, signal: Any, *args: Any) -> bool:
    """Emit a Qt signal only if `qobj` is still valid, swallowing C++ deletion races."""
    if not is_qt_valid(qobj):
        return False
    try:
        signal.emit(*args)
        return True
    except RuntimeError:
        return False


def clear_focus_safely(widget: Any) -> None:
    """Clear keyboard focus from `widget` or any focused descendant before hiding/closing on Wayland.

    Prevents QtWayland QWaylandTextInputv3::disableSurface() warnings & surface-focus SIGSEGVs
    when stacked/hidden/closed widgets contain focused QLineEdit/QPlainTextEdit controls.
    """
    if not is_qt_valid(widget):
        return
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            fw = app.focusWidget()
            if fw is not None and (fw is widget or (hasattr(widget, "isAncestorOf") and widget.isAncestorOf(fw))):
                fw.clearFocus()
        if hasattr(widget, "hasFocus") and widget.hasFocus():
            widget.clearFocus()
    except Exception:
        pass
