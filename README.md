# NookFM

**NookFM (v2.3.1)** is a modular, lightweight, offline-first Linux file manager pairing a **native Rust core & backend (`nookfm._nookfm_rs` via PyO3)** with a **Python + PySide6 (Qt6) UI**, engineered specifically for **Arch Linux** across both **XFCE (X11)** and **Niri (Wayland)** on modest hardware (tested against Dell Inspiron N5010 targets: Intel Core i3-M 370, 6 GB RAM, integrated graphics, 1366x768 display).

## Showcase

<video src="https://github.com/linuxkiller9000/nookfm/raw/main/docs/nookfm_showcase.mp4" controls muted width="720"></video>

If the player does not load, open the [showcase video](docs/nookfm_showcase.mp4) directly (62 s, under 1 MB, with narration and music).

## Architecture Split

- **Rust Core & Backend (`rust/nookfm_rs/`)**: GIL-free directory scanning & sorting, recursive folder size traversal, single-pass MD5/SHA1/SHA256 hashing, chunked copy/move/delete, `regex` batch rename/transfer planner & atomic 2-phase swap execution, `zip`/`tar`/`tar.gz` safe archives, FreeDesktop XDG Trash, MIME & `.desktop` file parsing, native `walkdir`+`regex` filename/content search, zero-alloc image header parsing, and atomic config I/O — with automatic pure-Python fallback if uncompiled.
- **Python + PySide6 UI (`nookfm/ui/`, `nookfm/settings/`, `nookfm/design/`)**: Unified Split View (`F3` / `Ctrl+\`, horizontal or vertical panes, `F6` switch, `Ctrl+Shift+U` swap), Thunar-style Spring-Loaded drag-hover navigation across folders/tabs/breadcrumbs/sidebar, empty-folder background context menus, Classic & Zen Browser-inspired layouts, collapsable single-tab bar, single-click hover selection, 3-tab Overview/Activity/History right inspector, hardware-accelerated `ffmpeg` thumbnail pipeline, Batch Actions dialog, live Settings search, and Plugin API v1.0 host.

## Core Modules

1. **s-search** — Live asynchronous search powered by `fd` / `ripgrep` (`rg`), native Rust `walkdir`+`regex` search, and bounded Python fallbacks, with filters, saved searches, and search history.
2. **side-view** — Modular lazy-loading inspector & preview engine with **Overview**, **Activity**, and **History** tabs, supporting images, animated GIFs, hardware-accelerated `ffmpeg` video keyframes/storyboards & audio waveforms, PDFs (`poppler`), bounded text/code/Markdown, archive listings, and async folder size calculation.
3. **ffc** — Universal Offline Conversion Center supporting modular engines (`ImageMagick`/`Pillow`, `FFmpeg`, `LibreOffice`, `Pandoc`, `Poppler`, `zip`/`tar`/`xz`/`7z`) with live capability detection, temporary output safety, presets, and batch queueing.
4. **view-process** — Integrated persistent task manager backed by SQLite, bounded worker pools (2 general workers + 1 conversion job by default), pause/resume/cancel/retry, and honest progress/indeterminate reporting.
5. **nice-l** — Cohesive design system with 8 genuinely distinct themes (`Nook Dark`, `Nook Light`, `Midnight`, `Graphite`, `Arctic`, `Minimal`, `Compact`, `Classic`), Classic + 4 Zen layouts, customizable top-bar elements, custom overrides, and configurable reduced-motion animations.
6. **zoxide** — First-class integration with `zoxide`'s native frecency database (`Ctrl+J` quick jump).

## Repository Layout

- `build.sh` — Local Arch Linux AUR (`paru -Bi packaging/arch`) and portable AppImage (`--appimage`) build script with Python 3.14+ PyO3 ABI3 compatibility.
- `packaging/arch/` — Arch Linux `PKGBUILD` and `.SRCINFO`.
- `packaging/appimage/` — Standalone portable `AppImage` builder (`build_appimage.sh`).
- `packaging/xdg/` — `.desktop` launcher entry and scalable SVG icon.
- `rust/nookfm_rs/` & `.cargo/config.toml` — Native Rust core crate (`PyO3` `abi3-py310` + `PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1`).
- `nookfm/` — Python + PySide6 UI, design system, settings center, and pure-Python bridge fallbacks.
- `scripts/` — Dev helpers (`build_rust.sh`, `nookfm.sh`, `diagnostics.py`, `verify_all.sh`).
- `docs/` & `CHANGELOG_AND_PLUGINS.md` — Architecture, Arch installation, full changelog (`v0.1.0` → `v2.1.0`), and Plugin API v1.0 guide.

## Quick Start, Arch AUR & Portable AppImage

```bash
# Build & install NookFM as a local Arch Linux AUR package using paru:
./build.sh

# Or build a standalone portable AppImage (dist/NookFM-2.3.1-<arch>.AppImage):
./build.sh --appimage --download-tool

# Inspect / dry-run build configuration:
./build.sh --check
```

Development mode (without system install):

```bash
# Build native Rust core extension in-place (sudo pacman -S rust python-maturin)
./scripts/build_rust.sh

# Inspect environment, Rust core status & installed tools
python3 -m nookfm --diagnostics

# Launch NookFM
./scripts/nookfm.sh
```

See **`CHANGELOG_AND_PLUGINS.md`** for the complete chronological changelog (`v0.1.0` → `v2.1.0`) and full **Plugin Developer Guide**, `docs/INSTALL_ARCH.md` for Arch Linux installation, `docs/PLUGINS.md` for API v1.0 quick reference, and `docs/ARCHITECTURE.md` for module layout and limitations.
