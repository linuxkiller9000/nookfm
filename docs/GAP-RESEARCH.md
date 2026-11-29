# Gap research: Thunar, Nautilus, Dolphin versus NookFM

Sources read: KDE Dolphin docs (docs.kde.org/stable_kf6/en/dolphin/dolphin/dolphin-view.html), the KDE UserBase Dolphin file management page (userbase.kde.org/Dolphin/File_Management/en), the Arch wiki Dolphin page (wiki.archlinux.org/title/Dolphin), the Wikipedia file manager comparison, and several 2025 roundup articles (howtogeek, makeuseof, rottenwifi). The roundups agree on the headline features: tabs, split view, remote locations, archives, plugins, integrated terminal, bulk rename, custom actions, transfer queues.

Method for the table: I searched NookFM's source for each feature. "Has" means code and a menu or shortcut exist; I did not re-test each feature this session.

| Feature | Seen in | NookFM |
|---|---|---|
| Tabs, split view, terminal panel | Dolphin | Has |
| Bulk rename, custom actions | Thunar | Has |
| Tags/stars, trash restore, undo | Nautilus, Dolphin | Has |
| Remote locations (network) | all three | Has (network dialog) |
| Select by pattern | Thunar, Nautilus, Dolphin | Added this round (Ctrl+Shift+S) |
| Compare two files | Dolphin (via Kompare) | Added this round |
| Duplicate finder | none of the three ships one built in; common request | Added this round |
| Copy image to clipboard, Extract Here at top level | Nautilus, Dolphin | Added this round |
| Add to music queue | none | Added this round |

Candidates not built yet: disk usage view of a folder, folder-compare, open as root from the menu (code mentions root handling, needs a check), per-file-type default view memory.
