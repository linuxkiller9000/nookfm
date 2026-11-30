"""CLI and GUI entry point for `python -m nookfm` or `nookfm`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _fix_windowed_stdio() -> None:
    """A PyInstaller --windowed build has sys.stdout/stderr set to None when it is
    started without a console (Explorer, Start Menu). Any stray print() would then
    crash the app, so point them at devnull instead."""
    if not getattr(sys, "frozen", False):
        return
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _prefer_bundled_tools() -> None:
    """Frozen (PyInstaller) builds ship ffmpeg, yt-dlp and friends in a tools/ folder
    next to the executable. Put it on PATH so shutil.which() finds them first."""
    if not getattr(sys, "frozen", False):
        return
    tools_dir = Path(sys.executable).resolve().parent / "tools"
    if tools_dir.is_dir():
        os.environ["PATH"] = str(tools_dir) + os.pathsep + os.environ.get("PATH", "")


def main(argv: list[str] | None = None) -> int:
    _fix_windowed_stdio()
    _prefer_bundled_tools()
    parser = argparse.ArgumentParser(
        prog="nookfm",
        description="NookFM — Lightweight, modular PySide6 file manager for Arch Linux",
    )
    parser.add_argument("path", nargs="?", help="Optional directory to open on startup")
    parser.add_argument("--diagnostics", action="store_true", help="Print environment & engine diagnostics and exit")
    parser.add_argument("--quit", action="store_true", help="Ask the resident background process to exit")
    parser.add_argument(
        "--portable",
        action="store_true",
        help="Store config, cache, plugins, and history in a portable sidecar directory",
    )
    args = parser.parse_args(argv)

    if args.portable and not os.environ.get("NOOKFM_PORTABLE_DIR"):
        anchor = os.environ.get("APPIMAGE") or os.environ.get("NOOKFM_APPDIR")
        base = Path(anchor).resolve().parent if anchor else Path.cwd()
        os.environ["NOOKFM_PORTABLE_DIR"] = str(base / "NookFM.portable")

    if args.diagnostics:
        from nookfm.core.diagnostics import print_diagnostics

        return print_diagnostics()

    if args.quit:
        from PySide6.QtCore import QCoreApplication

        from nookfm.core.resident import send_to_resident

        QCoreApplication(sys.argv[:1])
        if send_to_resident("quit"):
            return 0
        print("nookfm: no resident background process is running", file=sys.stderr)
        return 1

    start_path = Path(args.path).expanduser().resolve() if args.path else None
    from nookfm.app import run_gui

    return run_gui(start_path=start_path)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
