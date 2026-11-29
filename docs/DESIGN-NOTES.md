# Design notes: what we take from Ember

Sources read (free, public): the transcript of "world's shortest UI/UX design course" (pickscribe.com/v/wIuVvCuiJhU), the description and transcript of "I Redesigned VLC After 25 Years" (youtube.com/watch?v=ERFeOgqk324), the chapter list of "I Redesigned the ENTIRE YouTube UI from Scratch" (gridvids.com), and juxtopposed.com (which only links out). I could not read the YouTube redesign transcript, so nothing below is claimed from it beyond its chapters (Branding, Layout, Explore, Home, Video). These are notes from text, not from watching the videos, so motion is inferred from her written points only.

## Her method, in her words
Main idea first, then user flow, wireframes, design system (colours, type scale, icons, components), then the six principles: hierarchy, contrast, balance, consistency, simplicity, interaction feedback. Colours: mostly neutral, one vivid accent, semantic colours with shade and transparent variants. Type: a small scale (about 14 small, 18 body, 32 title in her example).

## Principles she applies in the VLC redesign
1. Keep the product's personality. Keep the accent, keep the shape language (rectangular, slightly softer corners), do not copy the round look of every other player.
2. Put controls where people already look. Fullscreen and settings on the right, tracks (subtitles, audio) on the bottom right, title at the top.
3. One path per job. Menu bar and right-click menu repeated each other: merge them into one menu and one right-click menu, and remove duplicates.
4. Never make users leave what they are doing. Library opens in a side panel while the video plays; drag from library to queue.
5. Make the important thing big and findable. Thick seek bar, a continue prompt next to the playback controls instead of far away.
6. Settings live near the thing they affect, not in an "advanced" labyrinth. Replace typed numbers with sliders; offer relative and precise values.
7. Presets and memory: save per-show/per-folder settings so users do not redo them every episode.
8. Show feedback with the cause: the toast should also show the shortcut that was pressed, not only the action.
9. Home page: pinned items, recent files, continue where you left off, instead of an empty screen.
10. Chrome that gets out of the way: top and bottom bars appear on hover and vanish when the pointer leaves.
11. Distinct concepts stay distinct (queue vs playlist). Name things by what the user thinks, not what the code calls them.
12. Standard controls where users expect them: view mode, sort and search together in one toolbar; a sort option for the thing people actually want (unwatched first).

## What we steal for NookFM (each as an opt-in Hearth option, with a setting to go back)
| # | Idea | NookFM form | Setting |
|---|------|-------------|---------|
| 1 | Feedback shows the shortcut | Toasts for actions triggered by a shortcut append the key, e.g. "Moved to Trash (Del)" | design.toast_shows_shortcut |
| 2 | Continue where you left off + pinned + recent | Home page on new tab: Pinned, Recent folders, Recent files | design.home_page |
| 3 | One menu path | Already done: compact context menu; menu-bar duplicates audit next | files.context_menu_style |
| 4 | Side library without leaving the view | Media inspector panel keeps playing while you browse (exists for video; extend to audio queue) | existing inspector setting |
| 5 | Hover chrome | Optional auto-hide for the status bar and toolbar in zen mode | design.hover_chrome |
| 6 | Presets per folder | Remember view mode, sort, grouping per folder (partly exists) | existing per-folder memory |
| 7 | Thicker, easier seek bar with hover thumbnails | Music/video bar seek bar height option, waveform for audio later | design.thick_seek |
| 8 | Density and type scale | Comfortable / Compact density using a fixed scale (small 12, body 14, title 20) | design.density |

## What we adapt rather than copy
- Her VLC orange cone accent does not apply. Hearth keeps its own calm dark palette with one accent.
- Big centred play buttons are not used: she argues against them, and a file manager should stay quiet.
- No chat, no network-stream factory, no heavy dialogs.

## Icons
Hearth uses MonoSlate. No new icons are required for items 1, 2 (reuses folder, clock, pin), 5, 7, 8. Item 2 would use existing "pin" and "clock"; if MonoSlate lacks a "home" glyph, the one extra icon needed is: name `home`, use: new-tab Home page tab icon and toolbar Home entry.

# Design presets (v2.2.2): research notes per look

Presets are bundles of ordinary settings (`nookfm/design/presets.py`). Nothing is copied: no logos, icons, names or proprietary assets. We take only general layout ideas that the projects document publicly, and describe them in our own words. Hearth Dark stays the default; Settings > Appearance > Design > Restore Previous undoes a preset.

## Sources read
- Thunar: docs.xfce.org/xfce/thunar/the-file-manager-window and /4.18/preferences, docs.xubuntu.org/user/C/file-management.html
- Dolphin: docs.kde.org/stable_kf6/en/dolphin/dolphin/panels.html and dolphin-view.html, userbase.kde.org/Dolphin/File_Management/en
- Explorer: support.microsoft.com (File Explorer in Windows), learn.microsoft.com/en-us/archive/blogs/b8/improvements-in-windows-explorer
- Finder: support.apple.com/guide/mac-help (change how folders are displayed, organize your files in the Finder), support.apple.com/en-us/102650 (shortcuts)
- Ember: see the sections above.
These are written descriptions only. We did not inspect any screenshots of these apps, so colour and spacing are our own choices.

## What each preset takes
| Preset | Idea taken from public docs | NookFM settings it sets |
|---|---|---|
| Ember | Hierarchy first, one accent, chrome out of the way, Home page, thick controls | Hearth Dark, orange accent, spacious density, grid view, short toolbar, hover chrome, Start Page, thick seek, shortcut toasts, Zen Floating Canvas layout |
| Alcove (source list) | A sidebar of favourites on the left, a slim toolbar with a view switcher and search, Icon/List/Column/Gallery views, path bar | Hearth Light, blue accent, grid view, slim toolbar, rounded selections, no right panel |
| Compact GTK (Thunar-style) | Side pane on the left (shortcuts list by default, tree optional), location bar above the main area, plain details list | Classic look, Classic theme, compact density, details view, small icons, square selections, no right panel |
| Panels (Dolphin-style) | Movable panels (Places, Information) next to the view, split view, filter bar | Nook Light, blue accent, details view, split toggle on the toolbar, right panel on |
| Navigation Pane (Explorer-style) | Navigation pane, details view, preview/details pane toggles, command-style toolbar | Arctic, blue accent, details view, batch action on the toolbar, right panel on, Settings with a top tab strip |
| Mix | Ember hierarchy and hover chrome with the bright source list and rounded selections | Hearth Light, orange accent, spacious density, grid view |

## Settings window per preset
Left list or top tab strip, navigation width, row padding and selection style (pill, bar or flat) follow the preset. Search stays on top and works the same in every variant. Switch: `design.presets`.

## Still plain, honestly
Sidebar and list header styling are shared between presets; only theme, accent, density, sizes and toolbar differ. Per-preset sidebar styles are the next step.
