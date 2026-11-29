# NookFM

**NookFM (v2.4.1)** is a fast, calm, offline-first Linux file manager. A native Rust core (PyO3) sits under a Python + PySide6 (Qt6) UI. It is built for **Arch Linux** on XFCE (X11) and Niri (Wayland), and tuned for modest hardware.

![Hearth design](docs/img/hearth.webp)

## Showcase

<video src="https://github.com/linuxkiller9000/nookfm/raw/main/docs/nookfm_showcase.mp4" controls muted width="720"></video>

If the player does not load, open the [showcase video](docs/nookfm_showcase.mp4) directly (89 s, about 1 MB, with narration and music).

## Features

- **Three designs, plus variants.** Hearth (calm dark, the default), Ember (bolder) and Alcove (Finder style source list). Dolphin, Explorer and Thunar style layouts are also available. Pick an accent variant (blue, green, violet, rose, amber) in dark or light.
- **Previews.** A right panel with Overview, Activity and History tabs previews images, GIFs, video (ffmpeg keyframes), audio waveforms, PDFs, text, code, Markdown and archives.
- **Split view.** Two panes, horizontal or vertical (`F3`), with drag and drop between them.
- **Search.** Live search for names and contents (`fd`, `ripgrep` or the Rust search), with filters and saved searches.
- **Conversion center.** Offline image, audio, video, document and archive conversion (ImageMagick, FFmpeg, LibreOffice, Pandoc, 7z), with presets and a queue.
- **Batch tools.** Regex batch rename with live preview, batch actions, checksums (MD5, SHA1, SHA256) and properties.
- **Open With.** Scans XDG, Flatpak and Snap apps, supports a custom command, and has "Show all programs".
- **Archives.** Safe zip, tar and tar.gz create and extract.
- **Terminal panel** that opens in the current folder.
- **Web tabs in the sidebar** (`Ctrl+Shift+B` toggles files and web). Pages can follow your theme (`browser.page_theme`: auto, dark or light).
- **Media downloader.** Download audio or video from a link, from the sidebar or a web tab. Needs `yt-dlp` and `ffmpeg`.
- **Ad blocker.** EasyList and uBlock Origin lists (about 130k rules) plus uBO scriptlets and redirect resources, loaded with "Update lists". This is not the uBlock Origin extension. Settings: `browser.adblock`, `browser.adblock_ubo`.
- **Also:** tags and bookmarks, custom actions, a music bar, zoxide jump (`Ctrl+J`), a persistent task manager (pause, resume, retry), Trash, and a Plugin API v1.0. Every feature has a setting.

| | |
|---|---|
| ![Ember](docs/img/ember.webp) | ![Alcove](docs/img/alcove.webp) |
| ![Split view](docs/img/split.webp) | ![Conversion](docs/img/convert.webp) |
| ![Web tabs](docs/img/web.webp) | ![Downloader](docs/img/downloader.webp) |

## Architecture Split

- **Rust Core & Backend (`rust/nookfm_rs/`)**: GIL-free directory scanning & sorting, recursive folder size traversal, single-pass MD5/SHA1/SHA256 hashing, chunked copy/move/delete, `regex` batch rename/transfer planner & atomic 2-phase swap execution, `zip`/`tar`/`tar.gz` safe archives, FreeDesktop XDG Trash, MIME & `.desktop` file parsing, native `walkdir`+`regex` filename/content search, zero-alloc image header parsing, and atomic config I/O — with automatic pure-Python fallback if uncompiled.
- **Python + PySide6 UI (`nookfm/ui/`, `nookfm/settings/`, `nookfm/design/`)**: Unified Split View (`F3` / `Ctrl+\`, horizontal or vertical panes, `F6` switch, `Ctrl+Shift+U` swap), Thunar-style Spring-Loaded drag-hover navigation across folders/tabs/breadcrumbs/sidebar, empty-folder background context menus, Classic & Zen Browser-inspired layouts, collapsable single-tab bar, single-click hover selection, 3-tab Overview/Activity/History right inspector, hardware-accelerated `ffmpeg` thumbnail pipeline, Batch Actions dialog, live Settings search, and Plugin API v1.0 host.

## Core Modules

1. **s-search** — Live asynchronous search powered by `fd` / `ripgrep` (`rg`), native Rust `walkdir`+`regex` search, and bounded Python fallbacks, with filters, saved searches, and search history.
2. **side-view** — Modular lazy-loading inspector & preview engine with **Overview**, **Activity**, and **History** tabs, supporting images, animated GIFs, hardware-accelerated `ffmpeg` video keyframes/storyboards & audio waveforms, PDFs (`poppler`), bounded text/code/Markdown, archive listings, and async folder size calculation.
3. **ffc** — Universal Offline Conversion Center supporting modular engines (`ImageMagick`/`Pillow`, `FFmpeg`, `LibreOffice`, `Pandoc`, `Poppler`, `zip`/`tar`/`xz`/`7z`) with live capability detection, temporary output safety, presets, and batch queueing.
4. **view-process** — Integrated persistent task manager backed by SQLite, bounded worker pools (2 general workers + 1 conversion job by default), pause/resume/cancel/retry, and honest progress/indeterminate reporting.
5. **nice-l** — Cohesive design system with Hearth Dark and Hearth Light themes, the Hearth, Ember and Alcove designs, accent variants, and several layouts, customizable top-bar elements, custom overrides, and configurable reduced-motion animations.
6. **zoxide** — First-class integration with `zoxide`'s native frecency database (`Ctrl+J` quick jump).

## Repository Layout

- `build.sh` — Local Arch Linux AUR (`paru -Bi packaging/arch`) and portable AppImage (`--appimage`) build script with Python 3.14+ PyO3 ABI3 compatibility.
- `packaging/arch/` — Arch Linux `PKGBUILD` and `.SRCINFO`.
- `packaging/appimage/` — Standalone portable `AppImage` builder (`build_appimage.sh`).
- `packaging/xdg/` — `.desktop` launcher entry and scalable SVG icon.
- `rust/nookfm_rs/` & `.cargo/config.toml` — Native Rust core crate (`PyO3` `abi3-py310` + `PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1`).
- `nookfm/` — Python + PySide6 UI, design system, settings center, and pure-Python bridge fallbacks.
- `scripts/` — Dev helpers (`build_rust.sh`, `nookfm.sh`, `diagnostics.py`, `verify_all.sh`).
- `docs/` & `CHANGELOG_AND_PLUGINS.md` — Architecture, Arch installation, full changelog (`v0.1.0` → `v2.4.1`), and Plugin API v1.0 guide.

## Quick Start, Arch AUR & Portable AppImage

```bash
# Build & install NookFM as a local Arch Linux AUR package using paru:
./build.sh

# Or build a standalone portable AppImage (dist/NookFM-2.4.1-<arch>.AppImage):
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

See **`CHANGELOG_AND_PLUGINS.md`** for the complete chronological changelog (`v0.1.0` → `v2.4.1`) and full **Plugin Developer Guide**, `docs/INSTALL_ARCH.md` for Arch Linux installation, `docs/PLUGINS.md` for API v1.0 quick reference, and `docs/ARCHITECTURE.md` for module layout and limitations.

## Licence

NookFM is licensed under the GNU General Public License v3 (GPL-3.0-only). See `LICENSE`. If you distribute NookFM or a work based on it, you must release your source under the same licence. The uBlock Origin resources in `nookfm/web/ubo/` are GPLv3 as well, see `THIRD-PARTY-NOTICES.md`.
