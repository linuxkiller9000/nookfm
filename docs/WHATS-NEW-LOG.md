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

## Stress-test fixes
- Tags column no longer runs `gio` once per cell on the UI thread. 5,000-file folder, headless: 11.8 s -> 0.73 s to list. Tags set by other apps (extended attributes) are not shown in the column any more; actions still read them.
- Flat lists no longer loop over every row to set group-header spans (20,000 Python calls per listing, and a native crash at 20k files).
- Open/close of 12 windows: widget count and RSS flat (360 widgets, 128 MB), no leak found.

## Opt-in design options (see docs/DESIGN-NOTES.md)
- Settings > General > Notifications: show the shortcut in notifications (off by default).
- Link items pointing at GitHub, GitLab or Codeberg repositories show a repo-style card (repo name, forge). Offline only: no stars or description (that would need a network call). Shares the existing 'link cards' setting.
- Quick action by file type at the top of the file menu: Extract Here for archives, Copy Image (puts the picture on the clipboard) for images. Setting: Settings > Files > Quick Actions.
- Audio files: Add to Queue at the top of the file menu (appends to the music bar queue, starts playing if it is empty). Same Quick Actions setting.
- Select by Pattern (Ctrl+Shift+S, also in the empty-space menu): selects every item matching globs like *.png or IMG_20??*, case-insensitive, several patterns separated by spaces. Rebindable in the shortcut manager. Found as a gap versus Thunar, Nautilus and Dolphin.
- Find Duplicate Files (folder right-click > More, and the empty-space menu): scans on a worker thread by size, then a 64 KB head hash, then full SHA-256. Symlinks and empty files are ignored. Keeps the oldest copy in each set, ticks the rest, moves ticked files to Trash (undoable like any trash). Never removes every copy of a set. Setting: Settings > Files > Duplicates.
- Compare Files: select exactly two files, right-click > Compare Files. Shows a coloured unified diff (same look as the git diff), or says identical or binary. Text up to 2 MB; larger files are only checked for equality. Setting: Settings > Files > Compare.

- Thicker seek bar option in the music bar (Settings, Design; off by default).
- Start Page (Settings, Design; off by default): pinned folders then recently visited ones, in the sidebar Library section.
- Fixed: F2 inline rename and selection after rename raised an error and fell back to a dialog (a real bug, also in v2.2.0).
- Disk Usage: right-click a folder (More) or empty space > Disk Usage. Biggest items first with share bars; double-click a folder to open it; can move to Trash. Setting: Settings > Files > Disk Usage.
- Quick actions for text (Copy Text, up to 1 MB) and video (Copy Video Details: resolution, codec, fps, length, size via ffprobe). Same setting as the other quick actions (Settings > Files).
- Hover chrome (Settings, Design; off by default): the status bar hides and slides back when the pointer reaches the bottom edge of the window.
- Fixed: file names that are not valid UTF-8 made the list raise errors while painting (gio output decoding), and custom-icon lookups ran a gio process per file on the UI thread. Lookups now run on one background worker with a cache.
- Fixed: moving a folder out of a folder that is then replaced (Replace on a name that matches a parent folder) deleted the item being moved. It now refuses with a clear message. Cancelling a copy no longer leaves a half-written file behind.
- Fixed: if a paste or drop skipped some items, Undo could move the wrong file back to the wrong place (it matched sources and results by position). Undo now uses the exact pairs that moved. Undoing a copy that merged into an existing folder no longer deletes that folder.
- Replace is undoable: when a paste or drop replaces a file or folder, the old one goes to Trash and Undo brings it back. Setting: Settings > Files > Replace (on by default).
- Fixed: Batch rename now handles overlapping names (shifting a numbered series down) via temporary names, with rollback; real collisions are still refused and change nothing. Files with very long names (over about 240 bytes) can now be moved to Trash (the Trash info file used to push the name past the 255 limit).
- Fixed: if the open folder is deleted or moved by another program, the view used to sit on a ghost folder. It now moves to the nearest folder that still exists and says so. New setting Settings > Files > Live Refresh turns both live updates and this check off.
- Fixed: searching for a name that starts with a dash found nothing (fd read it as an option). An invalid regular expression now searches for the text as typed and says so, instead of finding nothing. Exact-match content search no longer breaks on brackets and parentheses.
- Fixed: tags on files inside a folder you rename or move now follow the folder (they used to be lost). A settings file (or import) with a section of the wrong type no longer breaks settings: the defaults for that section are kept.
