"""PySide6 GUI entrypoint with XFCE/X11 and Niri/Wayland platform compatibility."""

from __future__ import annotations

import faulthandler
import os
import sys
from pathlib import Path
from typing import Optional

from nookfm import __app_name__, __version__
from nookfm.core.application import NookCoreApp


def _configure_qt_platform() -> None:
    """Respect native Wayland (Niri) or X11 (XFCE) with graceful XWayland fallback."""
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("WAYLAND_DISPLAY"):
        # Prefer native Qt Wayland; Qt automatically falls back to xcb if wayland plugin missing
        os.environ.setdefault("QT_WAYLAND_DISABLE_WINDOWDECORATION", "0")


def _enable_crash_diagnostics(core: NookCoreApp):
    """Enable Python faulthandler for native SIGSEGV/SIGABRT diagnostics in state log."""
    try:
        log_path = core.paths.state_dir / "crash.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(log_path, "a", encoding="utf-8")
        faulthandler.enable(file=fh, all_threads=True)
        return fh
    except Exception:
        try:
            faulthandler.enable(all_threads=True)
        except Exception:
            pass
        return None


def run_gui(start_path: Optional[Path] = None) -> int:
    _configure_qt_platform()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from nookfm.core.resident import ResidentServer, send_to_resident
    from nookfm.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("nookfm")

    icon_path = Path(__file__).parent / "resources" / "icons" / "nookfm.svg"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    if send_to_resident("open\n" + (str(start_path) if start_path else "")):
        # A resident background process is alive: it opens the window, we exit now.
        return 0

    core = NookCoreApp()
    crash_fh = _enable_crash_diagnostics(core)
    core.themes.apply_to_app(app)

    win = MainWindow(core, start_path=start_path)

    def _open_window(path_text: str) -> None:
        w = MainWindow(core, start_path=Path(path_text) if path_text else None)
        w.show()
        w.raise_()
        w.activateWindow()

    if bool(core.config.get("general.background_mode", False)):
        app.setQuitOnLastWindowClosed(False)
        server = ResidentServer(parent=app)
        server.open_requested.connect(_open_window)
        server.quit_requested.connect(app.quit)
        if not server.listen():  # stale socket from a crash is cleared and retried inside
            print(
                "nookfm: background mode could not listen on its socket "
                f"({server.name}: {server._server.errorString()}); running without it.",
                file=sys.stderr,
            )

    def _on_about_to_quit() -> None:
        MainWindow._quitting = True
        for bar in list(MainWindow._kept_music_bars):
            try:
                bar.shutdown()
            except Exception:
                pass
        MainWindow._kept_music_bars.clear()
        for w in list(MainWindow._all_windows):
            try:
                w.cleanup_before_quit()
            except Exception:
                pass
        MainWindow._all_windows.clear()
        try:
            from nookfm.previews.mpv_backend import kill_all_players

            kill_all_players()
        except Exception:
            pass
        try:
            core.shutdown()
        except Exception:
            pass
        if crash_fh is not None:
            try:
                crash_fh.flush()
                crash_fh.close()
            except Exception:
                pass

    app.aboutToQuit.connect(_on_about_to_quit)
    win.show()
    return app.exec()
