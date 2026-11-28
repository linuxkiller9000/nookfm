"""System and dependency diagnostics for NookFM (usable from source tree, wheel, and AppImage)."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path

from nookfm import __plugin_api_version__, __version__
from nookfm.core.application import NookCoreApp
from nookfm.core.rust_bridge import rust_backend_status


def print_diagnostics() -> int:
    print(f"=== NookFM Diagnostics (v{__version__}, Plugin API {__plugin_api_version__}) ===")
    print(f"Python:          {platform.python_version()} ({sys.executable})")
    rs = rust_backend_status()
    if rs.active:
        print(f"Rust Core:       ACTIVE ({rs.name} v{rs.version}, {rs.target_arch}, {len(rs.features)} modules)")
    else:
        print(f"Rust Core:       FALLBACK (pure-Python; {rs.fallback_reason})")
    if os.environ.get("NOOKFM_APPIMAGE"):
        print(f"Runtime Mode:    Portable AppImage ({os.environ.get('APPIMAGE', 'AppDir')})")
    if os.environ.get("NOOKFM_PORTABLE_DIR"):
        print(f"Portable Home:   {os.environ['NOOKFM_PORTABLE_DIR']}")
    print(f"OS / Kernel:     {platform.platform()}")
    print(f"XDG_SESSION:     {os.environ.get('XDG_SESSION_TYPE', 'unset')}")
    print(f"DISPLAY:         {os.environ.get('DISPLAY', 'unset')}")
    print(f"WAYLAND_DISPLAY: {os.environ.get('WAYLAND_DISPLAY', 'unset')}")
    print(f"DESKTOP:         {os.environ.get('XDG_CURRENT_DESKTOP', 'unset')}")

    try:
        import PySide6

        print(f"PySide6:         {PySide6.__version__}")
    except ImportError:
        print("PySide6:         NOT INSTALLED (Arch: sudo pacman -S pyside6)")

    try:
        import PIL

        print(f"Pillow:          {PIL.__version__}")
    except ImportError:
        print("Pillow:          not installed (optional)")

    print("\n--- Optional External Utilities ---")
    tools = [
        ("cargo", "Build native Rust core extension (pacman -S rust)"),
        ("maturin", "Build/install PyO3 wheel (pacman -S python-maturin)"),
        ("fd", "Fast filename search (pacman -S fd)"),
        ("rg", "Fast content search (pacman -S ripgrep)"),
        ("zoxide", "Frecency directory jumping (pacman -S zoxide)"),
        ("ffmpeg", "Audio/video conversion & video thumbnails (pacman -S ffmpeg)"),
        ("ffprobe", "Media metadata inspection (pacman -S ffmpeg)"),
        ("magick", "ImageMagick 7 conversion (pacman -S imagemagick)"),
        ("convert", "ImageMagick conversion fallback"),
        ("soffice", "Office document conversion (pacman -S libreoffice-fresh)"),
        ("pdftoppm", "PDF page rendering (pacman -S poppler)"),
        ("pdfinfo", "PDF metadata (pacman -S poppler)"),
        ("pandoc", "Markup/document conversion (pacman -S pandoc)"),
        ("7z", "7z archive support (pacman -S 7zip)"),
        ("unrar", "RAR extraction support (pacman -S unrar)"),
        ("gio", "GVfs/GIO desktop integration (pacman -S glib2)"),
        ("xdg-open", "Desktop file opener (pacman -S xdg-utils)"),
        ("udisksctl", "Unprivileged drive mount/eject (pacman -S udisks2)"),
    ]
    for name, note in tools:
        found = shutil.which(name)
        print(f"  {name:12s}: {found or 'missing'}  ({note})")

    print("\n--- Headless Core & ffc Engine Probe ---")
    core = NookCoreApp(base_dir_override=Path("/tmp/nookfm_diag"), load_plugins=False)
    for st in core.conversions.registry.statuses():
        state = "AVAILABLE" if st.available else "MISSING"
        outs = ", ".join(sorted(st.supported_outputs)) or "none"
        print(f"  [{state:9s}] {st.name}: outputs=[{outs}]")
    core.shutdown()
    return 0
