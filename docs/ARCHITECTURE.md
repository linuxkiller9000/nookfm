# NookFM Architecture & Performance Notes

## Hybrid Rust Core + Python PySide6 UI (v2.1.0)

- **Rust Core & Backend (`rust/nookfm_rs/` -> `nookfm._nookfm_rs`)**: Compiled PyO3 native extension releasing the Python GIL (`py.allow_threads`) for directory scanning/sorting, `statvfs` disk usage, recursive folder statistics, single-pass MD5/SHA1/SHA256 hashing, chunked file copy/move/delete, regex batch rename/transfer & 2-phase swap staging, `zip`/`tar`/`tar.gz` safe bomb-guarded archives, FreeDesktop Trash, MIME & `.desktop` file parsing, `walkdir`+`regex` native search, image header inspection, bounded text previewing, and atomic config writes.
- **Python Bridge (`nookfm/core/rust_bridge.py`)**: Automatically loads `nookfm._nookfm_rs` when compiled (`./scripts/build_rust.sh`) and transparently falls back to pure Python if unbuilt or when `NOOKFM_DISABLE_RUST=1` is set.
- **UI & Plugin Layer (Python + PySide6)**: Keeps all Qt6 desktop widgets, Dual-Pane Split View (`split_pane.py`), Thunar-style Spring-Loaded drag-hover navigation (`dnd.py`), themes, Zen layouts, dialogs, settings, and in-process Python plugins clean, scriptable, and decoupled from low-level I/O bottlenecks.

## Package Layout

- `packaging/arch/` & `packaging/xdg/`: Arch Linux AUR `PKGBUILD`, `.SRCINFO`, `.desktop` entry, and SVG icon (built & installed locally via root `./build.sh` using `paru`).
- `rust/nookfm_rs/`: Native Rust PyO3 crate (`Cargo.toml` + modular `src/*.rs`).
- `nookfm/core/`: Rust bridge (`rust_bridge.py`), XDG path resolution (`paths.py`), atomic JSON configuration (`config.py`), thread-safe `EventBus` (`events.py`), dependency container (`services.py`), and `NookCoreApp` (`application.py`).
- `nookfm/design/` (**nice-l**): Color/typography/spacing/radius/animation tokens, 8 distinct preset themes, custom theme import/export, dynamic QSS compiler, and CPU-friendly `QPropertyAnimation` helpers.
- `nookfm/filesystem/`: Rust-accelerated directory browser, chunked copy/move with conflict resolution, batch rename/transfer engine, XDG Trash (`files` + `info/*.trashinfo`), MIME + `.desktop` app launcher, safe archive creation/extraction (path-traversal and bomb guards), POSIX permissions, `/proc/mounts` + `lsblk` + `udisksctl` integration, and desktop clipboard MIME interoperability.
- `nookfm/search/` (**s-search**): Async search via `fd` + `rg`, in-process native Rust `walkdir`+`regex` search, and bounded Python fallbacks, filters, cancellation tokens, history, and saved searches.
- `nookfm/navigation/`: Tab back/forward history, drag-and-drop bookmarks/favorites/custom path & command shortcuts, and native `zoxide` integration.
- `nookfm/previews/` (**side-view**): Hardware-accelerated `ffmpeg` keyframe/storyboard/waveform disk-cached thumbnails (`~/.cache/nookfm/thumbnails/`), Rust/Python image header parsing, `ffprobe` media metadata, `poppler` PDF inspection, and 64 KiB bounded text/code/Markdown previewing.
- `nookfm/tasks/` (**view-process**): Bounded worker pool (default 2 general workers, 1 conversion worker), pause/resume/cancel/retry, and SQLite persistent history (`~/.local/state/nookfm/nookfm.db`).
- `nookfm/conversion/` (**ffc**): Modular registry (`ImageConversionEngine`, `FFmpegConversionEngine`, `DocumentConversionEngine`, `ArchiveConversionEngine`), temporary file staging, output validation, presets, and batch execution.
- `nookfm/plugins/`: Manifest discovery, API v1.0, enable/disable persistence, and exception isolation.
- `nookfm/ui/` & `nookfm/settings/`: PySide6 3-pane interface designed for 1366x768, Dual-Pane Split View (`split_pane.py`), Spring-Loaded drag-hover (`dnd.py`), 6 view modes, Classic + 4 Zen Browser-inspired layouts, Overview/Activity/History tabs, Batch Actions dialog, and searchable 11-category Settings Center.

## Performance Guardrails (Intel i3-M 370 / 6 GB RAM)

- No GPU acceleration required; no Electron/Chromium/WebEngine.
- Heavy filesystem scans, hashing, search, and archive packing run in compiled Rust without holding the Python GIL.
- Text previews cap reads at 64 KiB; thumbnail cache enforces configurable MiB eviction and uses single-frame `ffmpeg` decode rather than continuous streaming `mpv`.
- Default concurrency is 2 background workers and 1 heavy conversion job to keep the UI responsive.

## Documented Limitations

- Native GUI rendering requires `PySide6` and an X11 (XFCE) or Wayland (Niri) display session.
- Building the Rust extension (`_nookfm_rs`) requires `rust`/`cargo` (and optionally `python-maturin`) on the target machine (`./scripts/build_rust.sh`); without compiling it, NookFM runs transparently in pure-Python fallback mode.
- `ffc` format availability reflects whichever external tools (`ffmpeg`, `imagemagick`/`Pillow`, `libreoffice`, `pandoc`, `poppler`, `7z`) are installed on the machine; missing tools are reported with Arch `pacman` install hints rather than silently installed.
