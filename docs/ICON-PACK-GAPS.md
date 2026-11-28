# MonoSlate icon pack: what NookFM still needs

Status: every name below is now in the bundled pack (both MonoSlate-Dark and
MonoSlate-Light), and NookFM looks each one up before falling back to a Nerd
Font glyph or a plain word. The list stays as the record of what the UI asks for.

The pack ships 1720 icons. File-type icons (mimetypes), Places, apps and the
common media controls are covered. This is the list of names NookFM looks up
that the pack does not have yet, grouped by where they are used. Each line is
the exact filename to add, what it should show, and where it goes.

## Navigation and toolbar

Already in the pack and just needs wiring: `go-previous`, `go-next`, `go-up`,
`go-home`, `view-refresh`, `edit-find`, `view-grid`, `view-list`,
`view-list-details`, `preferences-system`.

| File | Should show | Used for |
| --- | --- | --- |
| `view-compact.svg` | three short lines with a small square | Compact list button |
| `view-column.svg` | three vertical panels of decreasing width | Column browser button |
| `view-tree.svg` | a folder with indented child rows | Tree view button |
| `split-view.svg` | one square divided by a vertical line | Split view toggle |
| `view-hidden.svg` | an eye with a slash | Show hidden files toggle |
| `sidebar-right.svg` | a rectangle with a filled strip on the right | Side panel toggle |
| `folder-jump.svg` | a folder with an arrow entering it | Zoxide quick jump |
| `convert.svg` | two documents with an arrow between them | Conversion center |
| `batch.svg` | two overlapping documents with a gear | Batch actions |
| `help-browser.svg` | a question mark in a rounded square | Keyboard shortcuts |
| `view-more.svg` | three horizontal dots | Toolbar overflow menu |

## Sidebar, places, tags

| File | Should show | Used for |
| --- | --- | --- |
| `tag.svg` | a luggage tag with a hole | Tag rows in the sidebar |
| `folder-tag.svg` | a folder with a tag on it | Tagged folder rows |
| `non-starred.svg` | a hollow five-point star | Star action on an unstarred file |

## File types

| File | Should show | Used for |
| --- | --- | --- |
| `text-x-javascript.svg` | a page marked JS | JavaScript files |
| `application-x-iso.svg` | a disc image | .iso files |
| `application-x-bittorrent.svg` | a page with a magnet arrow | .torrent files |

## Git

| File | Should show | Used for |
| --- | --- | --- |
| `git-branch.svg` | a line splitting into two with dots at the ends | Branch entries |
| `git-commit.svg` | a dot on a horizontal line | Commit rows |
| `git-modified.svg` | a page with a small pen | Modified file badge |
| `git-added.svg` | a page with a plus | New file badge |
| `git-deleted.svg` | a page with a minus | Deleted file badge |

## Media player

Already in the pack: `media-playback-start`, `media-playback-pause`,
`media-playback-stop`, `media-skip-backward`, `media-skip-forward`,
`audio-volume-high`, `audio-volume-medium`, `audio-volume-muted`,
`view-fullscreen`.

| File | Should show | Used for |
| --- | --- | --- |
| `view-restore.svg` | two overlapping squares | Leaving fullscreen |
| `media-playlist-repeat.svg` | a loop of two arrows with a dot | Repeat toggle |
| `media-playlist-shuffle.svg` | two crossing arrows | Shuffle toggle |
| `media-seek-forward.svg` | a triangle with a right arrow bar | Skip forward |
| `media-seek-backward.svg` | the mirror of it | Skip back |
| `media-eject.svg` | a triangle over a line | Eject |
| `media-queue.svg` | three stacked lines with a play triangle | Music queue |

## Dialogs and settings

Already in the pack: `dialog-information`, `dialog-warning`, `dialog-error`,
`dialog-question`, `edit-copy`, `edit-cut`, `edit-paste`, `edit-delete`,
`edit-rename`, `document-new`, `folder-new`, `list-add`, `list-remove`,
`zoom-in`, `zoom-out`, `utilities-terminal`, `window-close`.

| File | Should show | Used for |
| --- | --- | --- |
| `edit-find-replace.svg` | a magnifier with a pen | Search replace controls |
| `view-sort-ascending.svg` | three bars growing up with an arrow | Sort indicator |
| `view-sort-descending.svg` | the mirror | Sort indicator |
| `pan-down.svg` | a small downward chevron | Collapsible sidebar headers |
| `pan-up.svg` | the mirror | Collapsible sidebar headers |
| `sidebar-collapse.svg` | a rectangle with a left chevron | Collapse all |
| `preferences-plugins.svg` | a puzzle piece | Plugins settings page |

Once these exist, NookFM looks each name up in the active pack first and only
falls back to a Nerd Font glyph or a plain word when the name is absent, so a
partial pack still renders everywhere.
