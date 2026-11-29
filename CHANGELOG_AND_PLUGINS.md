# NookFM — Complete Version History, Architecture Evolution & Plugin Guide

NookFM is a native Linux file manager built for **Arch Linux** (XFCE/X11 and Niri/Wayland) and modest hardware (such as Intel Core i3-M 370, 6 GB RAM, 1366×768 displays). It pairs a **native Rust core & backend (`nookfm._nookfm_rs` via PyO3)** with a **Python + PySide6 (Qt6) desktop UI**.

---

## Part 1: Complete Chronological Version & Update History

Every major milestone, feature addition, refactor, removal, and stability fix across NookFM's evolution is documented below.

### v0.1.0 — Native Arch Linux Foundation (No Electron)
- Built from the ground up as a **100% native Python + PySide6 Qt6 application** (no Electron, Chromium, WebEngine, or telemetry).
- Established modular core architecture:
  - **Core (`nookfm/core/`)**: XDG Base Directory path resolution (`paths.py`), atomic JSON configuration (`config.py`), thread-safe `EventBus` (`events.py`), and `NookCoreApp` headless container (`application.py`).
  - **Filesystem (`nookfm/filesystem/`)**: `os.scandir` directory browser, chunked 256 KiB copy/move with conflict resolution (`skip`, `replace`, `rename`, `cancel`), FreeDesktop XDG Trash (`files` + `info/*.trashinfo`) with restore support, XDG MIME + `.desktop` app launcher, POSIX permissions inspector/editor, `/proc/mounts` + `lsblk` + `udisksctl` mount/eject, and desktop clipboard MIME interoperability.
  - **`s-search` (`nookfm/search/`)**: Async search backed by `fd` and `ripgrep` (`rg`) with bounded fallbacks, extension/size/date filters, saved searches, and history.
  - **`side-view` (`nookfm/previews/`)**: Lazy disk-cached preview inspector for images, text/code/Markdown (capped at 64 KiB), PDFs (`poppler`), archives, and async folder statistics.
  - **`ffc` (`nookfm/conversion/`)**: Modular offline conversion center (`ImageConversionEngine`, `FFmpegConversionEngine`, `DocumentConversionEngine`, `ArchiveConversionEngine`) with temporary output staging and capability detection.
  - **`view-process` (`nookfm/tasks/`)**: Bounded worker pool (2 general workers + 1 conversion job) with SQLite persistent history (`~/.local/state/nookfm/nookfm.db`), pause/resume/cancel/retry controls.
  - **Plugin System (`nookfm/plugins/`)**: Discovery in `~/.local/share/nookfm/plugins/`, `plugin.json` manifest loader, API v1.0, and exception isolation.

### v0.2.0 — Low-RAM Tuning, `nice-l` Themes & Media Inspection
- Tuned defaults and memory guardrails for dual-core 6 GB RAM machines (`256 KiB` stream chunks, `64 KiB` text preview cap, configurable thumbnail cache MiB eviction).
- Introduced **nice-l** design system with **8 distinct themes**:
  `Nook Dark`, `Nook Light`, `Midnight`, `Graphite`, `Arctic`, `Minimal`, `Compact`, `Classic` — plus custom accent/background/text/selection overrides and JSON theme import/export.
- Added animated GIF support and initial media inspection via `ffprobe`.

### v0.3.0 — Shortcut Overlay Modal, Smart "Extract Here" & Drag-and-Drop
- Added global **`Ctrl+/`** keyboard shortcut overlay dialog (`nookfm/ui/shortcuts.py`) listing active bindings and plugin-registered shortcuts.
- Added safe **Extract Here** (`resolve_extract_here_dir`) creating a conflict-resolved folder matching the archive name (handling multi-suffix names like `.tar.gz`, `.tar.xz`, `.tar.bz2`, `.zip`, `.7z`, `.rar`) with strict path-traversal, symlink-escape, and zip-bomb size/count guards.
- Expanded drag-and-drop targets across file rows/folders, tab bar, sidebar bookmarks/places, and the `ffc` converter drop zone.

### v0.4.0 — Dedicated PySide6 Batch Actions Dialog
- Added **`BatchActionsDialog` (`Ctrl+B`)** (`nookfm/ui/dialogs/batch_actions.py`) backed by the modular batch planner (`nookfm/filesystem/batch.py`), confirming NookFM stays purely native PySide6:
  - **Bulk Rename**: Find & replace (plain text or regex), prefix/suffix, case transformations (`keep`, `lower`, `upper`, `title`, `snake`), zero-padded numbering, optional extension editing, and **two-phase temporary staging** so swapping filenames (`a.txt` ↔ `b.txt`) succeeds without collisions.
  - **Bulk Move**, **Bulk Copy**, **Bulk Symlink**, and **Bulk Chmod** modes with a live **Before / After / Status** dry-run preview table and conflict policy selector (`rename`, `skip`, `replace`).

### v0.5.0 — 3-Tab Right Inspector & Custom Command Sidebar Shortcuts
- Reorganized the right inspector (`nookfm/ui/activity_panel.py`, `inspector.py`) from a crowded single activity panel into **3 clean tabs**:
  1. **Overview**: File/folder metadata, visual preview, folder size breakdown, permissions summary, and quick actions.
  2. **Activity**: Live view dedicated strictly to currently active (`queued`, `running`, `paused`) transfers and conversions.
  3. **History**: Persistent log of completed, failed, and cancelled jobs backed by SQLite, with retry/clear controls.
- Upgraded **Custom Shortcuts** in the left navigation sidebar (`nookfm/ui/navigation_sidebar.py`): users can pin either **directory/file paths** OR **custom shell commands** with `{dir}`, `{file}`, `{files}` placeholder expansion (`MimeService.expand_command_placeholders`) and optional terminal execution (`run_in_terminal`).

### v0.6.0 — Drag-and-Drop Responsiveness, Overview Quick Actions & AI Trial
- Fixed drag-and-drop inside directory views (`nookfm/ui/file_view.py`) so dragging files onto folders or between views triggers move/copy operations cleanly without stalling the event loop.
- Added configurable quick action buttons directly inside the **Overview** tab: **Copy**, **Cut**, **Delete**, plus a **`+` button** allowing users to bind extra custom overview actions (`sidebars.overview_shortcuts`).
- Prototyped 100% local offline AI indexing (Needle 3) — subsequently evaluated and removed in v1.0.0 per user preference to maximize system responsiveness.

### v1.0.0 — Hardware-Accelerated FFmpeg Thumbnail Pipeline & AI Removal
- **Removed AI / Needle 3 subsystem** completely so NookFM remains lean, deterministic, and low-CPU/RAM.
- **Replaced live-streaming `mpv` preview playback** in `MediaPreviewPlayer` (`nookfm/ui/media_player.py`) and `ThumbnailCache` (`nookfm/previews/thumbnails.py`):
  - Live `mpv` window embedding caused system lag and sluggish thumbnail loading.
  - Replaced with a **low-latency, hardware-accelerated `ffmpeg` keyframe pipeline** (`detect_ffmpeg_hwaccel` probing `vaapi` → `qsv` → `vulkan` → `cuda` → `vdpau` with `/dev/dri/renderD128` auto-detection and software fallback).
  - Extracts single keyframes on demand (`extract_video_frame_at`), generates multi-frame scrub-bar storyboards (`generate_video_storyboard`), extracts audio album art / static waveform PNGs (`extract_audio_cover`), and stores thumbnails in a bounded 256-entry in-memory LRU + disk cache with MiB eviction.

### v1.1.0 — Zen Browser-Inspired Layouts, Collapsing Single Tab & Settings Search
- Upgraded **Settings → Appearance** (`nookfm/settings/pages/appearance_pages.py`) & layout manager (`nookfm/ui/layouts.py`):
  - Preserved **`classic`** as the default layout while adding **4 Zen Browser-inspired layouts**:
    - `zen_sidebar`: Compact vertical rail combining navigation & workspace controls.
    - `zen_single`: Distraction-free top-chrome minimal frame with hover-reveal toolbar.
    - `zen_compact`: Tight vertical density maximizing file list height on 1366×768 screens.
    - `zen_clean`: Borderless clean canvas hiding auxiliary chrome until hovered.
  - Added granular **Top Bar Element visibility toggles** (`appearance.topbar_elements`: back/forward, up, home, path bar, view switcher, search button, new tab, sort, hidden toggle, split/settings buttons).
  - **Single-Tab Auto-Collapse Behavior**: When only one tab remains, the tab strip automatically collapses smoothly after `single_tab_collapse_delay_ms`, reveals again on hover (`_zen_top_trigger`), and **closing the final tab exits the application**.
  - **Settings Live Search**: Added an instant search bar inside `SettingsWindow` (`nookfm/settings/window.py`) filtering across all 11 settings categories and highlighting matching controls.
  - Added configurable **Hover Selection in Single-Click Mode** (`files.hover_select_mode`, `files.hover_select_delay_ms`) so hovering selects items without accidentally opening them.

### v1.2.0 — Wayland/Qt6 Crash Stabilization & Single-Click Hover Fix
- **Startup Crash Fix**: Fixed `AttributeError: 'MainWindow' object has no attribute 'toolbar'` triggered inside `MainWindow.eventFilter` when `self._zen_top_trigger.hide()` dispatched Qt events prior to toolbar construction.
- **Wayland `QWaylandTextInputv3::disableSurface` SIGSEGV Stabilization**:
  - Created `nookfm/ui/qt_safety.py` (`is_qt_valid`, safe widget/signal helpers).
  - Audited and hardened teardown across all main panels and all modal dialogs (`batch_actions.py`, `shortcuts.py`, `search_panel.py`, `properties.py`, `zoxide_dialog.py`, `settings/window.py`, `misc.py`, `conversion.py`, `media_player.py`, `file_view.py`, `main_window.py`):
    - Explicitly clear active input focus inside `done()` / `closeEvent()` before Qt destroys Wayland surfaces so `text-input-v3` never disables a stale/null surface.
    - Guarded background-thread callbacks with locks + validity checks (`_pending_lock`, `safe_emit`, `events.emit("batch.completed")`) so destroyed dialogs never emit Qt signals.
    - Deferred dialog-invoked actions via `QTimer.singleShot(0, ...)` and released audio streams cleanly on close.
- **Single-Click Hover Selection Fix**:
  - Fixed `should_hover_select()` in `nookfm/ui/layouts.py` so explicit `"single_click_only"` mode works cleanly when `click_mode == "single"`.
  - Fixed `QModelIndex` conversion from `QPersistentModelIndex` (`self.model.index(target.row(), 0)`), enabled `Qt.WidgetAttribute.WA_Hover`, handled both `MouseMove` and `HoverMove` in `eventFilter`, deduplicated same-row hover events (preventing Detailed View column crossings from resetting the hover timer), added hover selection support to Miller Columns (`_ColumnListWidget`), and triggered `viewport().update()`.

### v2.0.0 — Native Rust Core & Backend (`nookfm._nookfm_rs`) + Python PySide6 UI
- **Major Core Rewrite in Rust (`rust/nookfm_rs/`)**:
  - Kept the **entire GUI (`nookfm/ui/`, `nookfm/settings/`, `nookfm/design/`) and Python Plugin API (`nookfm/plugins/`) in Python + PySide6** for rapid desktop UI iteration and scriptable extensibility.
  - Rewrote the heavy **core and backend** in compiled **Rust** exposed via **PyO3 / maturin** (`nookfm._nookfm_rs`):
    - `browser.rs`: Fast native `read_dir` + `symlink_metadata` + MIME classification + sorting (`scan_directory`, `stat_entry`), GIL-free recursive `calculate_folder_stats`, and `libc::statvfs` `disk_usage`.
    - `operations.rs`: Single-pass multi-algorithm streaming hashes (`compute_hashes`: MD5/SHA1/SHA256 with GIL released), recursive copy/move (`copy_item_native`, `move_item_native`), permanent delete (`delete_permanently_native`).
    - `batch.rs`: Compiled `regex` bulk rename rules (`apply_rename_rule_rs`), dry-run planners (`plan_batch_rename_rs`, `plan_batch_transfer_rs`), and atomic two-phase swap staging (`execute_batch_rename_rs`).
    - `search.rs`: Native `walkdir` + `regex` filename search (`native_filename_search`) and buffered UTF-8 line content search (`native_content_search`) bypassing Python GIL bottlenecks when `fd`/`rg` aren't installed.
    - `archives.rs`: Native `zip` / `tar` / `tar.gz` inspection, creation, and bomb/symlink/path-traversal-guarded extraction (`list_archive_rs`, `create_archive_rs`, `extract_archive_rs`).
    - `trash.rs`: FreeDesktop `.trashinfo` compliant `trash_move_rs` & `trash_list_rs`.
    - `mime.rs`: Extension & magic-byte MIME detection + fast `.desktop` application parser (`parse_desktop_files`).
    - `previews.rs`: Zero-allocation PNG/GIF/JPEG/WebP header inspector (`inspect_image_header`) and bounded text preview reader (`read_text_preview_rs`).
    - `events_config.rs`: Atomic temp-file + `fsync` + `rename` config writes (`atomic_write_text`) and JSON deep merge.
    - `types.rs`: Shared lock-free `CancelToken` (`Arc<AtomicBool>`) for instant cancellation from the Qt UI.
  - **Seamless Pure-Python Fallback (`nookfm/core/rust_bridge.py`)**: If `_nookfm_rs` is not compiled yet (or `NOOKFM_DISABLE_RUST=1` is set), NookFM automatically falls back to identical pure-Python implementations with zero broken imports.
  - Updated `pyproject.toml` (`maturin`), `PKGBUILD` (`rust`, `cargo`, `python-maturin`), `scripts/build_rust.sh`, CLI `--diagnostics`, and the Settings About diagnostics panel to build and inspect the native Rust backend.

### v2.1.0 — Empty-Folder Context Menu, Spring-Loaded Drag Hover, Unified Split View, Bug Fixes & `paru` AUR Packaging
- **Empty-Folder & Canvas Background Right-Click Fix**:
  - Right-clicking inside an empty folder (`_empty_state`), Gallery stage (`_gallery_page`), Miller Column whitespace or lists (`_column_scroll`, `_ColumnListWidget`), or empty canvas space in Detailed/Compact/Grid/Tree views now reliably opens the directory background menu (`New Folder...`, `New File...`, `New Desktop Launcher...`, `Paste`, `Refresh`, `View Mode`, `Sort By`, `Show Hidden Files`, `Open Terminal Here`, `Search This Folder...`, `Toggle Split View`, `Customize View & Settings...`).
  - Special views (`Trash` and `Recent Files`) display tailored empty-space menus (`Empty Trash`, `Refresh`) instead of invalid folder creation actions.
- **Thunar-Style Spring-Loaded Drag-Hover Navigation**:
  - Holding dragged files or folders over target locations automatically opens/switches to them after a configurable dwell delay (`files.spring_loaded_enabled`, `files.spring_loaded_delay_ms`, default `650 ms`), powered by `SpringHoverController` (`nookfm/ui/dnd.py`) with epoch & Qt validity guards:
    - **Folders** across Grid, Detailed, Compact, Tree, Gallery, and Miller Column views.
    - **Tabs** on horizontal `NookTabBar`, collapsed hover strip, and vertical `VerticalTabsRail`.
    - **Breadcrumbs** on both the main `Toolbar` and per-pane `SplitPaneWidget` headers.
    - **Sidebar Shortcuts** (`Places`, mounted `Drives`, `Starred`, `Bookmarks`, and `Custom` path shortcuts — safely excluding `Trash` and command items).
- **Unified Dual-Pane Split View (`nookfm/ui/split_pane.py`)**:
  - Toggle Split View via `F3`, `Ctrl+\`, the top-bar `◫` button (`appearance.topbar_elements.split_view`), or the empty background context menu.
  - Supports both **Side by Side (`horizontal`)** and **Top & Bottom (`vertical`)** orientations (`appearance.split_orientation`), persistent across sessions (`general.restore_split_state`).
  - Compact per-pane headers feature Active/Inactive indicator badges, spring-hover droppable `BreadcrumbBar`, inline path editing, Swap (`⇄`), Sync (`＝`), Orientation toggle (`⬓`/`◫`), and Close (`×`) controls.
  - Added cross-pane actions (`Open in Other Pane`, `Copy to Other Pane`, `Move to Other Pane`, `F6` switch active pane, `Ctrl+Shift+U` swap panes), while keeping the main toolbar, left sidebar, right inspector, and `s-search` synchronized with whichever pane is active.
- **Full Bug & Imperfection Audit Fixes**:
  - **Thumbnail Queue Fix (`nookfm/ui/file_view.py`)**: Replaced the bug that permanently blacklisted items into `_no_thumb_known` whenever >24 thumbnails were queued concurrently with a bounded `OrderedDict` queue (`MAX_INFLIGHT_THUMBS = 16`) that drains smoothly.
  - **History Back/Forward Tab Sync (`nookfm/ui/main_window.py`)**: Fixed `go_back()` and `go_forward()` so horizontal tab titles, tooltips, vertical tab rail, and pane headers always update cleanly.
  - **Pinned-Tab State Drift Fix (`nookfm/ui/tabs.py`)**: Stored pinned flags in `tabData(index)` instead of fragile integer index sets so moving or closing tabs preserves pin status accurately.
  - **Toolbar Hidden-Breadcrumbs Snap-Back Fix (`nookfm/ui/toolbar.py`)**: Editing the path when `appearance.show_breadcrumbs` is unchecked keeps the path bar editable cleanly instead of snapping back incorrectly.
  - **Sidebar Device Row Layout Leak Fix (`nookfm/ui/navigation_sidebar.py`)**: Wrapped each device entry inside a dedicated `QWidget` container in `refresh_devices()`.
  - **Media Player & Multi-Select Menu Cleanup (`nookfm/ui/media_player.py`, `nookfm/ui/context_menus.py`)**: Moved `QSize`/`QIcon` imports to module top, removed duplicate `setIconSize` call, and disambiguated `Batch Rename...` vs `Batch Move / Copy / Chmod...`.
- **`paru` AUR + Portable AppImage Packaging & Python 3.14+ ABI3 Support**:
  - Enabled `abi3-py310` in `rust/nookfm_rs/Cargo.toml` and added `[env] PYO3_USE_ABI3_FORWARD_COMPATIBILITY = "1"` in `.cargo/config.toml` and `rust/nookfm_rs/.cargo/config.toml` (plus `PKGBUILD`, `build.sh`, and `scripts/build_rust.sh`) so PyO3 compiles cleanly on Arch Linux Python 3.14+.
  - Added executable root `./build.sh` supporting one-command local AUR build & install via `paru -Bi packaging/arch` (`--pkg-only`, `--srcinfo`, `--check`/`--dry-run`, `--noconfirm`, `--all`) AND portable AppImage generation via `./build.sh --appimage` (`packaging/appimage/build_appimage.sh`, with `--download-tool` / `--appdir-only` and `--portable` sidecar config mode).
  - Organized Arch packaging cleanly under `packaging/arch/` (`PKGBUILD`, `.SRCINFO`), AppImage tooling under `packaging/appimage/`, and desktop assets under `packaging/xdg/` (`nookfm.desktop`, `nookfm.svg`).

### Unreleased - smoother preview video, right-click keeps your selection

- Preview video is now decoded, scaled and rate-limited by ffmpeg in a separate process, and the interface only paints finished small frames. The built-in Qt picture is the fallback. In my headless 1-core test of a 1080p clip the app's own CPU fell from about 34% to about 10% of a core. ffmpeg's own CPU is extra and not in that number. Not tested on real hardware.
- New settings (Settings > Media): preview picture engine, preview frame rate (20), preview picture width (640), hardware decoding.
- Right-click on a selected item keeps the whole group. In single-click mode, hovering no longer collapses a multi-selection, and a right-button release no longer counts as a click in the column and tree views.

### v2.4.2 — one player at a time, no black previews, no stray mpv

- Only one thing plays at a time: the music bar, the right-panel preview and the Space preview share one playback hub, so starting one pauses the others. Opening a file in another app stops them all first.
- Video in the previews is drawn by NookFM itself from the decoder's frames (no native video widget, which could stay black inside the panel).
- Previews never use mpv by default: ffmpeg stills plus built-in playback (`media.preview_mpv`, default off). The Space preview never uses mpv.
- mpv is capped to at most one audio and one video session in the whole app, reused (`media.mpv_session_cap`, default on). mpv never opens a window of its own next to the preview.

### v2.4.1 — Fixes: .url in the Nook browser, no stray mpv window, no autoplay

- A `.url` file now opens in the Nook browser tab. The preview card and the right-click menu have "Open in external browser". Setting: Browser > "Open .url files in" (`browser.link_open`, default `nook`).
- Video preview no longer opens a separate mpv window. On Wayland (and any non-X11 session) mpv cannot draw inside the panel, so Qt plays the video in the panel instead. Opening a file in another player first stops the preview, so only one player runs.
- Previews never start on their own (`media.autoplay` stays off). New `media.stop_on_leave` (default on): playback stops when the preview is hidden, the tab changes or another player opens.
- NookFM is now licensed under the GNU GPLv3 (`LICENSE` added; pyproject, PKGBUILDs, Cargo.toml updated).
- Web pages need a click before video or audio plays (`browser.block_autoplay`, default on). A web tab that is making sound shows "(sound)" in its tab name, so a forgotten tab is easy to spot.

### v2.4.0 — Browser release: downloader, ad blocker, page dark mode, web tabs in the sidebar

Includes everything below down to "Web tab follows the theme".

#### uBlock Origin pieces in the ad blocker (GPLv3, see THIRD-PARTY-NOTICES.md)
- uBlock Origin's own scriptlets (153 incl. helpers: set-constant, abort-on-property-read, json-prune, prevent-fetch/xhr, remove-node-text, cookies, ...) are generated from its source into `nookfm/web/ubo/scriptlets.json` and run by a page script per site (main world and isolated world). `##+js()` filters and `#@#+js()` exceptions from the lists are applied; `trusted-*` scriptlets only for the uBO-* lists.
- `$redirect=` / `$redirect-rule=` use uBlock Origin's replacement resources (noop.js, 1x1.gif, google-analytics, gpt, ima ...), served by a small loopback-only server because Chromium refuses a redirect to data: URLs.
- Site specific element hiding (`site##.x`, `site#@#.x`), `:style()`, and procedural filters `:has-text()`, `:upward()`, `:remove()`, `:matches-css()`, `:min-text-length()` (re-implemented, not copied). Entity domains (`site.*`) and `$important`, `$denyallow` are supported.
- Update lists now also downloads uBlock filters, badware, privacy, quick-fixes and unbreak (about 7 MB in total, 130k rules; loads in about 1.5 s). Setting `browser.adblock_ubo` (default on) turns the uBlock pieces off.
- Still not supported: HTML filtering (`##^`), `$removeparam`, `$csp`, `$header`, `:xpath()`, `:matches-attr()`, `:matches-path()`, `:others()`, `:watch-attr()`, dynamic filtering, the logger and element picker, and scriptlets inside iframes use the top page's rules only for the top frame.

#### Page dark mode
- Web pages follow the app theme: setting `browser.page_theme` = auto (default, follows the theme), dark, or light. Uses Chromium's forced dark rendering, so light pages are darkened; pages that already have a dark style keep it. Updates live when the theme or setting changes. Settings > Files > Page colours.
- Web tab toolbar keeps a usable address field on narrow widths: the Browser button hides, then Back/Forward/Reload shorten.

#### Ad blocker for the web tab
- Built-in blocker (not the uBlock Origin extension): a request interceptor reads EasyList-style filter lists (`||host^`, `|`, `*`, `^`, `@@` exceptions, `$third-party`, `$domain=`, resource types) plus generic element-hiding rules. Not supported: scriptlets, `:has()` and procedural cosmetic rules, `$redirect`, `$csp`.
- Setting `browser.adblock` (default on), Settings > Files > Ad blocker, with an Update lists button (downloads EasyList and EasyPrivacy to the app data folder). A built-in small list works without any download.
- Per-site switch: the Ads button in the web tab (`browser.adblock_allow`). It shows the blocked count.
- Chrome extensions: QtWebEngine 6.12 can load an unpacked extension folder, but uBlock Origin is a Manifest V2 extension and was not made to work here, so no extension manager was built.
- Web tab buttons keep whole labels; the Browser button hides when the panel is narrow.

#### Media downloader
- **Download button in the web tab** and a **Downloader section in the left sidebar** (paste a link, pick Audio or Video and quality, Download). One shared engine (`nookfm/media/downloader.py`, ported from Yank MB3): yt-dlp for audio (mp3, m4a, opus, flac, wav) and video (mp4, mkv, webm, up to best/2160p..360p), ffmpeg for conversion and joining, spotdl optional for Spotify links. Queue with progress and Cancel; folder, format and quality are remembered. Clear messages when yt-dlp or ffmpeg is missing. Settings: `browser.downloader` (web tab button) and `sidebars.downloader` (sidebar section), both on by default.

#### Web tab follows the theme and lives in the sidebar tab list
- Web tabs are listed in the sidebar TABS list under the folder tabs (with the vertical-tabs layouts), one list: click a web tab to show it, click a folder tab to go back to the files, x closes. The top strip keeps only Back/Forward/Reload/address/Browser, coloured from the active theme. Without the sidebar list the old top tab strip and a Files button remain. Ctrl+Shift+B (Files / Web in Shortcuts) switches between files and web.

### v2.3.3 — Web addresses in the address bar
- Bug sweep: the Variant picker now follows Apply Design and Restore Previous, and Restore Previous resets the variant.
- A web address typed or pasted in the address bar opens in the web tab (if on and installed) or the default browser, instead of "Path does not exist". Setting: Files & Folders > Address bar. A missing qt6-webengine now shows a clear toast, and a failed browser hand-over falls back to xdg-open.

### v2.3.2 — Open With, settings and design variants
- **Open With** lists every installed program: it now scans `XDG_DATA_DIRS`, Flatpak and Snap exports, and keeps hidden (NoDisplay) entries such as imv and imv-dir. A "Show all programs" box lists programs that do not declare the file type. A custom command line (for example `imv-dir %f`) can be typed, is saved in `files.open_with_commands`, and can be remembered per type.
- **Layout Editor button** no longer disappears when a design is applied; old configs that lost it get it back once.
- **Settings**: removed the duplicated Hover Selection rows from General, the old Keyboard page (Shortcuts covers it), and renamed two repeated labels.
- **Design variants**: each design can be shown in its own colours, dark, light, or with a blue, green, violet, rose or amber accent. Turn off in Settings > Appearance (`design.variants`).

### v2.3.1 — Designs renamed
- Designs now carry NookFM's own cozy names: Atlas became **Hearth** (themes "Hearth Dark" and "Hearth Light"), Jux became **Ember**, the Finder-style source list became **Alcove**. Dolphin, Explorer and Thunar-style layouts keep their descriptive labels.
- Nothing breaks: internal ids are unchanged, saved choices keep working, old theme names ("Atlas Dark", "Atlas Light") are rewritten in your config, saved layouts and preset backups on first start, and still resolve if an old file holds them. Tests: tests/test_design_rename.py.
- Older entries below keep the names they were released under.

### v2.3.0 — Right Panel, Full Names, Built-in Browser
- **Right panel fits its content.** Previews (image, GIF, video, text, cards) and metadata scale and wrap to the panel width, with soft breaks in long names. The panel itself keeps its fixed size and scrolls when needed.
- **Editable right panel.** Sections (preview, title, actions, details, extra), their order, visibility and preview height are settings and part of saved layouts (`inspector.*`). Quick-action buttons are editable: add, remove, drag to reorder, any core action, any built-in action, custom command. Designs set sensible defaults. Settings > Sidebars and the layout banner open the editor.
- **Full file names on hover.** `files.name_display`: expand over neighbours (default), tooltip, wrap to 3 lines, or middle elision keeping the extension. Optional tooltip and delay. Nothing else moves.
- **Select on hover, open on single click** (`files.hover_open`, off by default): all views.
- **Built-in browser (optional, off by default, `browser.builtin`).** A pasted `http(s)://` or `www.` address in the search bar opens in a web tab panel inside NookFM (tabs, back, forward, reload, address field, Browser button, Files button). QtWebEngine is imported only on first use; if it is off or missing, the address opens in your default browser. Optional package `qt6-webengine` (about 95 MB download, 284 MB installed on Arch). Measured headless: about 0.2 s import, about 350 MB memory with a page open. Known trade-off: Chromium crashes PySide when an app-wide Python event filter exists, so the dialog-look filter is removed on first web use; dialogs opened after that keep the theme but not the per-look extras until restart.

### v2.2.3 — Compact Rail Polish
- Compact Rail: drive and network entries now get a drive or network icon instead of a letter; the preset was re-checked at real size (56 px icons-only rail, address bar at the bottom, files visible).
- Rail is now 40 px with 18 px icons and tight spacing by default; `sidebars.rail_width` (32-72) and `sidebars.rail_icon_size` (14-28) are settings.
- The video preview no longer says "1 frames" (it reads "1 frame") and hides the one-thumbnail strip; the Inspector details card has more padding and a fixed key column, so audio and video metadata are no longer cramped.

### v2.2.2 — Design Presets and Restyled Settings
- **Design presets** (`nookfm/design/presets.py`): Settings > Appearance > Design picks a whole look in one step: Atlas Dark (default), Jux, Source List (Finder-style), Compact GTK (Thunar-style), Panels (Dolphin-style), Navigation Pane (Explorer-style) and Mix (Jux plus source list). A preset only writes ordinary settings (theme, accent, density, icon sizes, default view, window layout, toolbar elements, sidebar, per-part looks), so everything stays editable and Restore Previous returns your own values. Original looks from public docs, no trademarks or assets; research notes are in `docs/DESIGN-NOTES.md`.
- **Settings window follows the preset**: left list or top tab strip, navigation width, row padding and selection style, with search unchanged. Switch: `design.presets`.
- **Per-preset sidebar, list, grid and header styling**, and the sidebar now highlights the place that matches the current folder (`sidebars.highlight_current`, default on).
- **Settings Apply button**: changes are staged, with an unsaved count, Apply, Revert, and a Close prompt (Apply, Discard, Keep Editing). `settings.apply_instantly` (default off) brings back instant apply. Many changes now apply in one batch (`ConfigManager.batch()`), and applying a preset takes about 0.7 s instead of 5 to 6 s (headless numbers). Root cause of the lag: the Fusion style and palette were re-set on every change.
- **Element style** (Settings > Appearance, `appearance.element_style`): Theme default, Flat, Soft rounded, Sharp square, Outlined, Light glass, Compact. It shapes buttons, inputs, combos, checks, tabs, menus, tooltips, scrollbars, cards, dialogs and the status bar, independent of the colour theme. Each design picks a default and you can override it. Off with `design.presets`.
- **Compact Rail**: `sidebars.icons_only` (a 56 px icons-only left sidebar, names in tooltips, thin dividers, current place highlighted) and `appearance.address_bar_position` (top or bottom) work in any design, and a ready "Compact Rail" design combines them with the Atlas look.
- Not done in 2.2.2: Jux hover and motion polish was cut. The path bar has no per-design style of its own.
- **Fixed**: pack icons were never recolored on light themes (a missing enum name in `tint_icon`), so toolbar icons were nearly invisible on light themes. Detail-list selection no longer rounds each cell.

### v2.2.1 — Start Page, Disk Usage, Safer Replace & Robustness Pass
- **Start Page** (`design.home_page`): optional productivity-first home with recent, pinned and quick actions; off by default-safe toggle in Settings.
- **Disk Usage view** (`files.disk_usage`): per-folder size breakdown.
- **Thick seek bar** (`design.thick_seek`) and **hover chrome** (`design.hover_chrome`) Atlas options; text and video quick actions.
- **Replace to Trash** (`files.replace_to_trash`, default on): Replace sends the old file to Trash first, and the whole operation undoes as one step. Replace guard, cancelled-copy cleanup, and undo pairing fixes.
- **Live refresh** (`files.live_refresh`) with vanished-folder handling; tags follow folder moves; batch rename overlap and long-name fixes; invalid-UTF-8 names and non-blocking gio lookups; search edge cases; config sections of the wrong type no longer crash startup.
- **Fixed**: F2 inline rename lost focus (real bug in `file_area()` use), with the two focus tests repaired.

### v2.2.0 — Atlas Interface Redesign, Layout Editor, Faster Startup & Background Mode
- **Atlas interface looks (`nookfm/design/parts.py`)**: a per-part look registry now styles the toolbar, sidebar, file list and grid, right inspector, status bar, dialogs, media player, music bar, terminal panel, and the settings window. Every part can be switched independently in Settings > Appearance, and choosing Classic everywhere restores the old interface exactly. The toolbar gains a Command Palette (Ctrl+K) button, and dialogs pick up the app's look through a dedicated one-check filter instead of app-wide event filtering.
- **Layout editor (`nookfm/ui/layout_editor.py`)**:
  - Milestone 1: Ctrl+Shift+E (or the More-menu item) toggles edit mode with region outlines; drag the edges between sidebar, file area and right panel to resize; save named layouts, apply, delete, export/import as JSON, and reset to the shipping arrangement.
  - Milestone 2: drag top-bar groups (nav buttons, location bar, view switcher, inspector toggle, search) left or right to reorder them, persisted as `appearance.topbar_order`; drag sidebar section headers to reorder sections, persisted as `sidebars.section_order`. Both orders travel with saved layouts and export/import.
- **Startup speed**: lazy dialog imports, a dedicated one-check dialog-look filter, and `set_style_if_changed` (skipping stylesheet re-parses when nothing changed) brought startup from 628/510 ms (cold/warm, headless) down to 430/455 ms. Lazy-building the secondary pane, terminal panel and music bar until first use brought it to ~400 ms.
- **Background mode (`nookfm/core/resident.py`)**: with `general.background_mode` enabled (Settings > General, off by default), the first process stays resident after its last window closes and listens on a local socket; later launches forward their path to the resident and exit immediately, so windows open from the already-warm process. `nookfm --quit` asks the resident to exit. Stale sockets from a crash are cleared and retried automatically.
- **Packaging**: fixed the PKGBUILD checker's shell-value parsing so quoted fields with spaces (like `pkgdesc`) validate; the paru PKGBUILD (`packaging/aur`) and local-repo script are covered by `tests/test_packaging.py`.

---

## Part 2: Building, Packaging (AUR / `paru` / Portable AppImage) & Verifying

### Local Arch Linux AUR Build & Install (`paru`)
On Arch Linux with `paru` and `base-devel` installed, run the root build script as your normal user:

```bash
./build.sh
```

Useful flags:

```bash
./build.sh --check          # Dry-run syntax, ABI3 Cargo config, and layout check
./build.sh --pkg-only       # Build .pkg.tar.zst locally via makepkg without installing
./build.sh --srcinfo        # Regenerate packaging/arch/.SRCINFO
./build.sh --appimage       # Build portable dist/NookFM-2.1.0-<arch>.AppImage
./build.sh --appimage --download-tool  # Auto-fetch appimagetool and build AppImage
```

Portable AppImage execution:

```bash
./dist/NookFM-2.1.0-x86_64.AppImage --portable   # Uses sidecar NookFM.portable/ data dir
```

### Development Rust Core Build
On Arch Linux, install the Rust toolchain and PyO3 builder:

```bash
sudo pacman -S rust python-maturin pyside6
```

Build and link the native Rust extension (`nookfm._nookfm_rs`) in release mode (`lto = "thin"`, `opt-level = 3`, stripped):

```bash
./scripts/build_rust.sh
```

Verify that NookFM loads the compiled Rust backend:

```bash
python3 -m nookfm --diagnostics
# Expect: Rust Core:       ACTIVE (nookfm_rs v2.1.0, x86_64, 10 modules)
```

To force pure-Python fallback for A/B benchmarking or debugging:

```bash
NOOKFM_DISABLE_RUST=1 python3 -m nookfm
```

---

## Part 3: How Plugins Work in NookFM (Developer Guide — API v1.0)

Even with the Rust core active in v2.0.0, **plugins run cleanly in Python** against NookFM's `NookCoreApp` and PySide6 UI via `PluginContext`.

### 1. Where Plugins Live

Install each plugin in its own subdirectory inside your XDG data directory:

```text
~/.local/share/nookfm/plugins/<plugin-id>/
├── plugin.json      # Required metadata & entry point
└── plugin.py        # Python module containing your plugin class
```

NookFM discovers directories inside `core.paths.plugins_dir` on startup (`PluginManager.discover_and_load()`). Users can enable or disable individual plugins persistently from **Settings → Plugins** (`plugins.disabled_plugins`).

---

### 2. Security Model & Error Isolation

> **Important Security Notice:** NookFM plugins execute **in-process inside the NookFM Python interpreter** with the **exact same OS user permissions** as NookFM itself. They are **not sandboxed** (no container or seccomp isolation).
>
> NookFM **does** provide **error isolation**: uncaught exceptions during plugin manifest parsing, activation, deactivation, metadata lookup, preview generation, or search are caught and logged cleanly so a faulty plugin will not crash the file manager. Only install plugins from sources you trust.

---

### 3. Manifest File (`plugin.json`)

Every plugin directory must contain `plugin.json` (or `manifest.json`):

```json
{
  "id": "word-count",
  "name": "Word & Line Counter",
  "version": "1.0.0",
  "description": "Adds line/word count metadata to side-view and a context menu action for text files.",
  "author": "Your Name",
  "min_api_version": "1.0",
  "entry_point": "plugin.py:WordCountPlugin",
  "capabilities": ["context_menu", "metadata_provider"],
  "dependencies": [],
  "permissions_note": "Executes in-process with NookFM user permissions."
}
```

#### Manifest Field Reference

| Field | Required | Description |
| :--- | :--- | :--- |
| `id` | Yes | Unique slug identifier (defaults to directory name if omitted). |
| `name` | Yes | Human-readable display name shown in Settings → Plugins. |
| `version` | Yes | Semantic version string (e.g. `"1.0.0"`). |
| `description` | No | Concise explanation of what the plugin adds. |
| `author` | No | Author or maintainer name. |
| `min_api_version` | Recommended | Minimum `PluginContext` API version required (currently `"1.0"`). Plugins requesting a newer incompatible major/minor version are skipped with an error note. |
| `entry_point` | Yes | `"<relative_file.py>:<ClassName>"` (defaults to `"plugin.py:Plugin"`). |
| `capabilities` | No | Informational list of capabilities used (e.g. `"context_menu"`, `"toolbar"`, `"sidebar_page"`, `"settings_page"`, `"preview_handler"`, `"conversion_engine"`, `"metadata_provider"`, `"search_provider"`, `"shortcut"`, `"theme"`). |
| `dependencies` | No | Optional list of required plugin IDs or external notes. |
| `permissions_note` | No | Shown to users when inspecting the plugin. |

---

### 4. Plugin Lifecycle (`activate` & `deactivate`)

Your entry-point class must implement `activate(self, ctx: PluginContext) -> None` and optionally `deactivate(self) -> None`:

```python
from nookfm.plugins.api import PluginContext


class MyPlugin:
    def __init__(self) -> None:
        self._ctx: PluginContext | None = None

    def activate(self, ctx: PluginContext) -> None:
        self._ctx = ctx
        # Register actions, providers, shortcuts, themes, or UI pages here

    def deactivate(self) -> None:
        # Clean up timers, open handles, or background threads if any
        self._ctx = None
```

When a plugin is disabled or NookFM exits, `PluginManager` invokes `deactivate()` and clears all actions/pages/providers registered by that `plugin_id`.

---

### 5. Complete `PluginContext` API Reference

All capabilities are accessed through the `ctx: PluginContext` instance passed to `activate(ctx)`.

#### A. Context Menu Actions
Add entries to the right-click menu for files, folders, empty canvas space, or any selection:

```python
from nookfm.plugins.api import ContextMenuAction

ctx.register_context_action(
    ContextMenuAction(
        action_id="my_plugin.inspect_sha",
        label="Compute SHA-256",
        targets="file",  # "file" | "folder" | "empty" | "any"
        shortcut="",
        callback=lambda entries, current_dir: ...,
    )
)
```

#### B. Toolbar Actions
Add custom buttons directly onto NookFM's top toolbar:

```python
from nookfm.plugins.api import ToolbarAction

ctx.register_toolbar_action(
    ToolbarAction(
        action_id="my_plugin.quick_sync",
        label="Sync",
        tooltip="Run folder sync script",
        callback=lambda current_dir, selected_entries: ...,
    )
)
```

#### C. Custom Sidebar & Settings Pages (PySide6 Widgets)
Because the UI remains in Python + PySide6, plugins can build rich native Qt panels:

```python
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
from nookfm.plugins.api import SettingsPageSpec, SidebarPageSpec

def make_sidebar_widget(parent: QWidget) -> QWidget:
    w = QWidget(parent)
    lay = QVBoxLayout(w)
    lay.addWidget(QLabel("Custom Plugin Panel"))
    return w

ctx.register_sidebar_page(
    SidebarPageSpec(page_id="my_plugin.sidebar", title="Notes", widget_factory=make_sidebar_widget)
)
ctx.register_settings_page(
    SettingsPageSpec(page_id="my_plugin.settings", title="My Plugin", widget_factory=make_sidebar_widget)
)
```

#### D. Metadata Providers (Overview Side-View Rows)
Inject computed key/value metadata rows into the right-hand **Overview** tab whenever a user selects or hovers over a file:

```python
from nookfm.filesystem.browser import FileEntry

class LineCountMetadataProvider:
    provider_id = "word-count-meta"

    def provide_metadata(self, entry: FileEntry) -> dict[str, str]:
        if entry.is_dir or entry.category != "text" or entry.size > 512 * 1024:
            return {}
        text = entry.path.read_text(encoding="utf-8", errors="replace")
        return {
            "Lines": str(len(text.splitlines())),
            "Words": str(len(text.split())),
        }

ctx.register_metadata_provider(LineCountMetadataProvider())
```

#### E. Custom Preview Handlers (`side-view`)
Handle custom file formats in the preview pane by returning a `PreviewData` object:

```python
from nookfm.filesystem.browser import FileEntry
from nookfm.previews.manager import PreviewData

class IniPreviewHandler:
    handler_id = "ini-inspector"

    def can_preview(self, entry: FileEntry) -> bool:
        return not entry.is_dir and entry.path.suffix.lower() == ".ini"

    def build_preview(self, entry: FileEntry) -> PreviewData:
        content = entry.path.read_text(encoding="utf-8", errors="replace")[:8192]
        return PreviewData(
            path=entry.path,
            kind="text",
            title=entry.name,
            subtitle="INI Configuration",
            text_preview=content,
            metadata={"Size Bytes": str(entry.size)},
        )

ctx.register_preview_handler(IniPreviewHandler())
```

#### F. Custom Search Providers (`s-search`)
Contribute results alongside `fd`, `rg`, and the native Rust search walker:

```python
from typing import Callable
from nookfm.search.filters import SearchQuery
from nookfm.search.providers import SearchHit

class CustomSearchProvider:
    provider_id = "tag-search"

    def search(self, query: SearchQuery, is_cancelled: Callable[[], bool]) -> list[SearchHit]:
        # Return matching SearchHit instances; respect is_cancelled()!
        return []

ctx.register_search_provider(CustomSearchProvider())
```

#### G. Custom Conversion Engines (`ffc`)
Register new conversion engines with `ctx.register_conversion_engine(engine)` implementing `ConversionEngine` (`nookfm/conversion/registry.py`) so new input → output format pipelines appear automatically inside `ffc`.

#### H. Keyboard Shortcuts, Themes, Persistent Settings & Notifications
- **Shortcuts**: `ctx.register_shortcut("Ctrl+Alt+W", "Count words in selection", callback)` (appears automatically in the `Ctrl+/` overlay).
- **Custom Themes**: `ctx.register_theme("Solarized Dusk", {...})` (registers directly into `nice-l` `appearance.custom_themes`).
- **Plugin Settings**:
  - `val = ctx.get_setting("max_kb", 512)`
  - `ctx.set_setting("max_kb", 1024)` — persisted automatically inside NookFM's `config.json` under `plugins.plugin_settings.<plugin_id>`.
- **Status/Toast Notifications**: `ctx.notify("Finished counting lines!", level="info")` (`"info"`, `"warning"`, `"error"`).
- **App Services (`ctx.app`)**: Access `ctx.app.browser`, `ctx.app.operations`, `ctx.app.search`, `ctx.app.tasks`, `ctx.app.config`, and `ctx.app.events` (`EventBus`) — automatically accelerated by NookFM's Rust backend whenever `_nookfm_rs` is compiled!

---

### 6. Included Working Example

See **`examples/plugins/word_count_plugin/`** (`plugin.json` + `plugin.py`). To try it locally on Arch Linux:

```bash
mkdir -p ~/.local/share/nookfm/plugins
cp -r examples/plugins/word_count_plugin ~/.local/share/nookfm/plugins/word-count
python3 -m nookfm
```

Select any text file in NookFM: **Overview** will display `Lines` and `Words`, and right-clicking shows **"Count Words & Lines"**.
