# Running list of additions (work branch)

Every item has a setting to turn it off. Newest first.

## Tester round 1
- Clear All Tags is fast (one bulk write) and no longer errors; tags follow rename and move; sidebar Tags section is on by default and updates live.
- Space previews the selection; shown as "Preview (Space)" in the shortcut manager.
- Audio files get cover-art thumbnails (generic fallback) in list and grid.
- Compact one-column context menu with submenus (Copy as, Convert, More). Setting: Files > Context Menu (Compact / Full).
- Live folder refresh via file watcher (create, delete, rename, move, external changes). 250 ms debounce.
- New > Link, Ctrl+V of a URL makes a link item, link items open in the browser.
- Music stops when NookFM closes (Settings > Music > "Stop music when NookFM closes", default on). mpv children die with NookFM (kernel parent-death signal plus atexit). NookFM does not use MPD.
- Startup: a hung background process no longer swallows a launch; stale socket is removed and a normal launch continues.
