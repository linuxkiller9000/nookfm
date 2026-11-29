# NookFM tester checklist (work in progress)

Tick each line on the Dell. Anything that fails, note what you saw; it gets fixed after the full pass.
This file is updated as each feature lands, so it is incomplete until the queue is done.

## Getting it running

- [ ] Install from the local AUR-style repo with `paru -S nookfm` (steps come with the packaging item). Expected: nookfm starts from the app menu and from a terminal with `nookfm`.
- [ ] Start it, close it, start it again. Expected: window size, view mode and open tabs come back.

## Searching and filtering

- [ ] Press `Ctrl+F`, type part of a file name that exists somewhere under your home folder. Expected: one box, results as you type, each row showing the place it lives; no separate search window.
- [ ] Press `Ctrl+Shift+F` in a folder with many files, type `a`. Expected: a filter bar appears above the files and the list narrows instantly with a count like `12 of 340`; `Esc` clears it and the full folder returns.
- [ ] With the filter bar open, open another folder. Expected: the filter clears (unless "Keep the filter text when moving to another folder" is on in Settings > Files).

## Views

- [ ] Switch between Grid, Detailed, Compact from the toolbar. Expected: each view renders, and view mode buttons show readable labels, not blank squares.
- [ ] Open a folder of photos and videos, then choose View > Media (or Settings > Files > default view). Expected: folders as chips, photos in full-width rows that keep each photo's real shape, videos as cards with a duration badge and file name.
- [ ] Hover a photo in Media view. Expected: outline plus the file name and pixel size along the bottom.
- [ ] Hover a video in Media view for about half a second. Expected: a play mark, then a still frame from inside the clip replaces the thumbnail.
- [ ] Select a few items in Media view with Ctrl and Shift. Expected: tinted with a check badge; the side panel shows the selection.
- [ ] Drag a photo from Media view onto a folder in the sidebar. Expected: it copies there.
- [ ] Turn on "Remember the view mode separately for each folder" in Settings > Files, set one folder to Media and another to List, then move between them. Expected: each folder opens in its own view.

## Tags and stars

- [ ] Right-click a file > Star. Expected: the star shows in the Tags column and the file appears under Starred in the sidebar.
- [ ] Right-click a file > Tags > Add Tag, type `work`. Expected: the tag appears in the Tags column, and the sidebar Tags section lists `work` with a count.
- [ ] Click `work` under Tags in the sidebar. Expected: only files with that tag are listed, the path bar reads "Tag: work" and the status bar shows the count.
- [ ] Right-click a tagged file > Tags > Remove tag. Expected: it disappears from the tag view and the count drops.
- [ ] Right-click a file > Tags > Clear All Tags. Expected: the Tags cell is empty.
- [ ] Move a tagged file to another folder with NookFM, then open its Tags. Expected: the tag survives the move (it is stored in the file's own metadata; on a filesystem without metadata support it is remembered by path instead).
- [ ] Settings > Files > turn off "Tags and stars". Expected: the Tags column empties and the sidebar Tags section disappears.

## Sidebar and right panel

- [ ] Settings > Sidebars: move Tags above Places with Move Up. Expected: the sidebar reorders immediately, without a restart.
- [ ] Rename "Library" to "Quick Access". Expected: the section header shows the new name and the rows inside stay as they were.
- [ ] Untick a section, then tick it back. Expected: it disappears and returns.
- [ ] Switch Density to compact. Expected: rows get tighter; back to comfortable makes them roomier again.
- [ ] Turn off "Show icons next to sidebar entries". Expected: text only, and icons return when re-enabled.
- [ ] Set Side to right. Expected: the navigation sidebar moves to the right of the file area and the right panel takes the left side.
- [ ] Right Panel Tabs: untick Changes and Activity. Expected: those tabs disappear. Pick "Always show tab: history" and untick History. Expected: History still shows because it is pinned.
- [ ] Press Reset sidebar layout. Expected: every sidebar setting returns to the default.

## Open With

- [ ] Right-click a file > Open With > Choose Application. Expected: a proper dialog, not a plain list: file name and type at the top, a search box, programs with their real icons, the ones that handle this type marked "recommended" and first, and the current default marked "default".
- [ ] Type part of a program name in the search box. Expected: the list narrows as you type and Enter opens with the top match.
- [ ] Tick "Remember this choice for files of this type", pick a program, then open another file of the same type. Expected: it opens in that program without asking again.
- [ ] Use "Set as default for this type". Expected: a toast confirms, and the next file of that type opens there by itself (this uses gio; when gio is missing it says so instead of failing silently).
- [ ] Open With on a file whose type has no program. Expected: the dialog opens instead of an error, and the choice is remembered.

## Group by

- [ ] Right-click empty space > Group By > Type, in the detailed list. Expected: bold section headers (Folders, Images, Videos, Audio, Documents, Archives, Code, Other) with the files under each, and each header spans the whole row.
- [ ] Repeat with Date modified, Size and First letter. Expected: sensible buckets ("Today", "Over 100 MB", "N"), folders always first for type and size.
- [ ] With grouping on, click a file, shift-click another, press Delete. Expected: selection works normally and headers cannot be selected.
- [ ] Group By > Nothing. Expected: one flat list again.
- [ ] Restart the app. Expected: the group choice is remembered, and Grid or Media view stays ungrouped.

## Playing media

- [ ] Single-click a video. Expected: it plays in place with transport controls that are readable (play/pause, seek, time, volume).
- [ ] Double-click a video. Expected: the full player opens; the same clip keeps playing position.

## Opening files

- [ ] Double-click a PDF, an image, a video, an archive, a text file and a script. Expected: each opens in the right program; unknown types ask what to open them with and remember the answer.
- [ ] Right-click a file and use Open With. Expected: a list of programs with real app icons.

## Icons and appearance

- [ ] Settings > Icons: pick the MonoSlate pack. Expected: every file type still has an icon (nothing blank), and the choice sticks after a restart.
- [ ] Right-click a file > Change icon, pick an image. Expected: that file shows the custom icon in all views.
- [ ] Right-click an AppImage or a `.desktop` file. Expected: its own program icon is extracted and shown, not a generic one.

## Settings

- [ ] Search inside Settings for "thumbnail". Expected: it jumps to the matching page and highlights the setting.
- [ ] Change a setting, press Reset on that page. Expected: it returns to the default and the change is applied live.

## Custom actions

- [ ] Right-click a file > Custom Actions > Edit Custom Actions. Expected: a list of actions on the left and a form on the right, with the first action already selected and its settings filled in.
- [ ] Add an action named "Edit in GIMP" with command `gimp %F`, file types `png, jpg`, applies to Files only, allow more than one. Save, then right-click a PNG. Expected: "Edit in GIMP" appears in Custom Actions and runs GIMP on the selection.
- [ ] Right-click a folder. Expected: that action does not appear, because it is set to files only.
- [ ] Add an action with "Run in a terminal window" ticked. Expected: it opens in your terminal (xterm, kitty, alacritty, foot, konsole or xfce4-terminal, whichever is installed); the terminal chosen in Settings > Behavior is used first.
- [ ] Add an action with "Ask before running" ticked. Expected: a confirmation names the action and the files before anything runs, and Cancel does nothing.
- [ ] Put `%d` in a command (for example `code %d`). Expected: it opens the folder you are currently browsing.
- [ ] Use "Test with selection". Expected: it runs against whatever is selected in the window, and says so when nothing is selected.
- [ ] Use Up and Down to reorder, Duplicate to copy one, Remove to delete. Save, reopen the editor. Expected: the order and the actions are exactly as you left them.
- [ ] Leave an action with no command and save. Expected: it is dropped instead of sitting in the menu doing nothing.

## Link and repo cards

- [ ] Put a `.url` file, a `.webloc` file and a `.desktop` shortcut in one folder, next to a folder that is a git repository. Expected: the shortcuts show a card with a chain glyph, and the repo shows a card with a branch glyph and a dot (accent when clean, orange when something is uncommitted).
- [ ] Raise Grid Icon Size in Settings > Appearance past 84 px. Expected: the cards gain text, the shortcut's name over the site and path, and the repo's name over its branch plus a "clean" or "N changed" badge.
- [ ] Right-click a shortcut. Expected: it opens the site in your browser, as before; the card is only a thumbnail.
- [ ] Select a repo folder and look at the side panel. Expected: Branch, Uncommitted and Upstream instead of just a folder summary.
- [ ] Settings > Appearance > Link and Repository Cards: turn link cards off, then repo cards off. Expected: the plain icons come back and the preview panel stops reporting repo facts.

## Music bar

- [ ] Double-click a song. Expected: the bar appears at the bottom above the status bar with the track title, artist, cover if the file has one, transport buttons, a seek bar and a volume slider, and the folder's other songs queue behind it.
- [ ] While it plays, navigate to another folder, open a tab and open a preview. Expected: the music keeps playing and the bar stays.
- [ ] Press next and previous. Expected: it moves through the folder's songs in order.
- [ ] Let a track end. Expected: the next one starts; with Repeat set to "Repeat the queue" the last track wraps to the first, and with "Repeat one track" it repeats itself.
- [ ] Press the shuffle button, then the repeat button. Expected: the queue shuffles and the repeat mode cycles off, all, one, and both choices survive a restart.
- [ ] Drag the seek bar. Expected: playback jumps and the time label follows.
- [ ] Press the × on the bar. Expected: the bar hides and playback stops; the next song you open brings it back.
- [ ] Settings > Files > Music Bar: untick "Show the persistent music bar". Expected: double-clicking a song opens it the old way instead.
- [ ] Restart the app after playing something. Expected: the bar comes back with the last queue, paused, at the same track.

## Keyboard shortcuts

- [ ] Settings > Shortcuts > Open the Shortcuts Manager. Expected: every action listed with its current binding, a search box, a category filter, and a keyboard drawing on the right.
- [ ] Click an action. Expected: its binding lights up on the physical keyboard (for example F3 on Toggle Split View) and the line underneath says whether it conflicts.
- [ ] Press a new combination in the key box. Expected: the list row and the keyboard update at once.
- [ ] Assign a combination another action already uses. Expected: the warning names that action instead of silently taking the key.
- [ ] Use Clear, then Reset This Action, then Reset All to Defaults. Expected: the binding empties, comes back, and every action returns to its shipped key.
- [ ] Save, then press the new key in the window. Expected: the action fires with the new key and the old key stops working.
- [ ] Press "Show Every Binding". Expected: every key in use lights up at once.

## Command palette

- [ ] Press Ctrl+K anywhere in the window. Expected: a small frameless box appears near the top with a search line and a list of actions.
- [ ] Type "split". Expected: the split-view actions come to the top, each showing its key, and unrelated actions drop out.
- [ ] Press Down and Up, then Enter. Expected: the selection moves and Enter runs the highlighted action and closes the box.
- [ ] Type "settings" and pick "Settings: Appearance". Expected: Settings opens on the Appearance page, not the first page.
- [ ] Type part of a shortcut name and run it, then check Settings > Shortcuts. Expected: Ctrl+K is listed there and can be rebound like any other shortcut.
- [ ] Press Esc. Expected: the box closes and nothing runs.

## Bulk toolkit

- [ ] Select six files of mixed types, right-click > Batch Actions (or Ctrl+B). Expected: one window with the queue on the left, the item count and total size at the top, and seven tabs: Rename, Move, Copy, Link / Chmod, Tags, Archive, Convert.
- [ ] Tags tab: type a tag, keep "Add", press Apply Tags. Expected: every checked item gains the tag and the file list shows it.
- [ ] Tags tab: switch to "Unstar every selected item" and apply. Expected: stars disappear from the selection.
- [ ] Archive tab: pick ZIP and press Create Archive. Expected: the archive name is filled in from the selection, the archive appears next to the files, and the summary names the size.
- [ ] Archive tab: change the format to .tar.gz and create again. Expected: the format sticks for next time.
- [ ] Convert tab: pick a format and press Convert Selection. Expected: it says how many files can become that format, converts them, and reports failures by name instead of stopping silently.
- [ ] Rename tab: check the live preview, then Execute Batch Action. Expected: names change exactly as previewed, and the preview hides itself on the Archive and Convert tabs.

## Embedded terminal

- [ ] Press Ctrl+` in any folder. Expected: a terminal panel opens under the file list, headed by the current path and "shell running", with the shell already in that folder.
- [ ] Type `ls` and press Enter. Expected: the listing appears in the panel, in colour-free text, and the prompt comes back.
- [ ] Type `cd src` then `pwd`. Expected: the cd sticks, because it is one long-lived shell, not one command per line.
- [ ] Navigate to another folder in the file list. Expected: the shell follows into that folder when "Follow the folder" is on.
- [ ] Press Clear, then Ctrl+C during a long command. Expected: the output clears, and Ctrl+C interrupts.
- [ ] Press Ctrl+` again, or the × on the panel. Expected: it hides and the shell is closed.
- [ ] Settings > Files & Folders > Embedded Terminal: switch the panel off, then press Ctrl+`. Expected: a toast says it is switched off instead of opening.

## Media player

- [ ] Open a folder with videos, click one, and press Play. Expected: the header line under the title names the player in use ("in-app player · mpv" on a machine with mpv, "QtMultimedia" without), and the video plays inside the preview.
- [ ] Press Next, then Prev. Expected: the player moves to the next and previous video or song in the same folder, wrapping around at the ends, and keeps playing.
- [ ] Drop two subtitle files beside a video (movie.srt, movie.en.srt) and play it with mpv. Expected: the CC button reads "CC 2", and pressing it cycles off, first file, second file, off, with the name shown under the frame.
- [ ] Change the speed box to 1.5x, then press Loop. Expected: playback speeds up, and at the end it starts again instead of stopping.
- [ ] Press Stop, then drag the seek bar. Expected: playback stops, and dragging seeks (mpv seeks live, QtMultimedia seeks on release).
- [ ] Settings > Media playback: set Video playback to "System player", play a video. Expected: the ↗ Open Player path is used instead of the in-app player.
- [ ] Settings > Media playback: switch "Load a subtitle file found beside the video" off and play a video with a subtitle. Expected: CC shows no count and nothing is loaded.
- [ ] Settings > Media playback: switch "Previous / Next buttons walk the other media in the folder" off. Expected: Prev and Next are greyed out.
- [ ] Read the grey line under the backend box. Expected: it says what this machine will actually do ("Playing inside NookFM with mpv" or "no mpv found on this machine").

## Git manager

- [ ] Open a folder inside a git repository and press Ctrl+Shift+G (or run "Git Manager" from Ctrl+K). Expected: a window opens titled with the repo name and branch, with a line under it counting the changes and saying whether you are ahead or behind.
- [ ] On the Changes tab, untick one file and press Commit with a message typed. Expected: the ticked files are staged and committed, the unticked one stays behind, and the header count drops.
- [ ] Press Stage selected, then Unstage selected. Expected: the "(staged)" / "(working tree)" note moves with the button.
- [ ] Select a file and press Show diff. Expected: the diff window for that file opens.
- [ ] Select a file and press Discard selected. Expected: it asks first (Settings > Git can turn that off), then the file returns to its committed state, and an untracked file is deleted.
- [ ] History tab: click a commit. Expected: the commit message, author, date and the patch appear on the right.
- [ ] Branches tab: type a name and press Create and switch. Expected: the header shows the new branch and the list marks it "(current)".
- [ ] Press Pull on a branch with no upstream. Expected: it reports the problem in the status line instead of hanging on a password prompt.
- [ ] Settings > Git: change "Commits shown in history" to 10 and reopen the manager. Expected: the history list is shorter.

## Document conversion without extra tools

- [ ] Right-click a `.md` file > Convert to. Expected: HTML, Text and PDF are offered even on a machine with no LibreOffice and no Pandoc.
- [ ] Convert a Markdown note to PDF, then open the PDF. Expected: a real PDF, with the file name as its title and the note's text, headings flattened, no backticks or asterisks left in the text.
- [ ] Convert the same note to HTML and open it. Expected: headings, bold, lists, quotes and code blocks are real HTML, and a `<script>` in the source shows as text rather than running.
- [ ] Convert an HTML page to Text. Expected: readable text with paragraphs and list items, scripts and styles dropped.
- [ ] Select several `.md` files and convert them at once. Expected: each gets its own output next to the source, and name clashes go through the usual conflict prompt.
- [ ] With LibreOffice or Pandoc installed, convert a `.docx` to PDF. Expected: the external engine is used and the built-in one does not get in the way.

## Server connections (SFTP and SMB)

- [ ] Press Ctrl+Shift+N (or run "Connect to Server" from Ctrl+K). Expected: a window with saved servers on top and the address form under it.
- [ ] Type sftp://user@host:22/folder in the Address line and press Tab. Expected: the fields fill themselves in.
- [ ] Press Connect on a machine with sshfs. Expected: it connects with your existing ssh keys (it never stops to ask for a password), the window closes, and the folder opens in the file list.
- [ ] Press Connect on a machine without sshfs. Expected: the status line says sshfs is not installed and what to install, and nothing hangs.
- [ ] Connect with "Remember this server" ticked, reopen the window. Expected: the server is listed by its name.
- [ ] Select a saved server and press Disconnect. Expected: it unmounts and the folder stops being reachable.
- [ ] Select a saved server and press Forget. Expected: it leaves the list.
- [ ] Settings > Network: change the mount folder and add an sshfs option (e.g. Compression=yes). Expected: the next connection uses them.

## Repositories list

- [ ] Press Ctrl+Shift+R (or the Repositories button inside the Git manager, or "Repositories" from Ctrl+K). Expected: a window listing the repositories in this folder by name, each with its branch and change count.
- [ ] Switch "Show" to Home, then to Saved repositories. Expected: the list follows, and saved ones stay after a restart.
- [ ] Double-click a repository. Expected: the window closes and NookFM opens that folder.
- [ ] Paste a clone URL (git@github.com:user/repo.git) into the Clone row, pick a folder, press Clone. Expected: it clones with your existing ssh keys and the new repository appears in the list.
- [ ] Press Clone twice with the same target. Expected: it says the folder already exists and is not empty instead of overwriting anything.
- [ ] Press Clone with no URL. Expected: it asks for a URL.
- [ ] Select a repository and press Remove from list. Expected: it leaves the list but stays on disk.

## VLC redesign theme

- [ ] Settings > Appearance, pick "VLC Redesign Dark". Expected: near-black window, neutral gray text, orange only on the active button, the focus ring and selected rows.
- [ ] Pick "VLC Redesign Light". Expected: paper whites and warm grays with the same orange family, nothing turning blue.
- [ ] Change the accent colour in Settings > Appearance. Expected: the orange is replaced everywhere, and switching back to a Nook theme still looks like Nook.
- [ ] Open the Repositories window and the Git manager in the new theme. Expected: corners are slightly softened rectangles, never circles, and the buttons keep their labels readable.

## Interface looks (Hearth redesign, part 1 of the plan)

- [ ] Settings > Appearance. Expected: an "Interface look" list with Classic everywhere, Hearth everywhere and Mixed, then one list per part underneath (Toolbar, Sidebar, File list and grid, Right panel, Status bar, Dialogs, Media player, Music bar, Terminal, Settings window).
- [ ] Pick "Hearth everywhere". Expected: every part list switches to Hearth at once.
- [ ] Set only the Toolbar list to Hearth and leave the rest Classic. Expected: the master list reads "Mixed (chosen per part below)".
- [ ] Pick "Classic everywhere". Expected: the master and every part list return to Classic and the app looks exactly as before.
- [ ] Settings > Appearance, theme list. Expected: "Hearth Light" and "Hearth Dark" sit beside the Nook and VLC themes, and choosing one changes colours without touching the per-part looks.

## Hearth look, part 2: toolbar

- [ ] Open the app. Expected: Hearth Dark is the theme out of the box, and the top bar carries a "Ctrl+K" button on the right.
- [ ] Press that Ctrl+K button. Expected: the command palette opens, exactly like the keyboard shortcut.
- [ ] Settings > Appearance: switch only Toolbar to Classic, leave the rest. Expected: the top bar returns to its old height and spacing while the rest keeps the new look.
- [ ] Settings > Appearance > Top Bar Elements: untick "Command palette". Expected: the Ctrl+K button leaves the bar and can be brought back.

## Hearth look, part 3: sidebar

- [ ] Open the app in Hearth Dark. Expected: the sidebar is darker than the file area, rows are taller, and the section headings read as quiet labels rather than buttons.
- [ ] Hover a sidebar row and click one. Expected: a soft hover fill, and the row you opened is filled while it stays current.
- [ ] Resize the sidebar narrower with the splitter. Expected: it stops at 200px in the Hearth look and no horizontal scrollbar appears; switch Sidebar to Classic in Settings and the old 160px floor returns.
- [ ] Settings > Appearance: set Sidebar to Classic, leave Toolbar on Hearth. Expected: the old dense sidebar comes back on its own while the new bar stays.

## Hearth look, part 4: file list and grid

- [ ] Open a folder in the detailed list. Expected: no accent-colored ring around the file area, no zebra stripes; rows sit on one calm surface with taller padding, a hairline under the column headers, and a slim scrollbar.
- [ ] Switch to the grid view and select one item. Expected: the card takes a soft rounded fill rather than a hard outline, and the right panel and status bar update to describe it.
- [ ] Turn on Split View. Expected: the pane you drive gets a thin accent-colored edge so you can tell panes apart; the other pane stays quiet. Turn split off and the edge disappears.
- [ ] Settings > Appearance: set "File list and grid" to Classic. Expected: zebra stripes and the old padding return while other parts keep the new look.

## Hearth look, part 5: right panel

- [ ] Select any file. Expected: the right panel sits on a sidebar-grey surface with a hairline edge, the selected tab carries a small accent underline, and the preview card is a quiet outlined card rather than a boxed panel.
- [ ] The quick actions (Open, Copy, Cut...) read as quiet text buttons; hovering one fills it gently. Disabled ones fade.
- [ ] Switch "Right panel" to Classic in Settings > Appearance. Expected: the old boxed panel returns while the rest keeps the new look.

## Hearth look, part 6: status bar

- [ ] Look at the bottom bar. Expected: it sits flat on the window with one hairline above it, item count and selection on the left, free space on the right, all in one quiet grey that stays readable.
- [ ] Switch "Status bar" to Classic in Settings > Appearance. Expected: the old boxed strip returns.

## Hearth look, part 7: dialogs

- [ ] Select a few files and open the bulk rename dialog. Expected: it sits on the dark window color, the focused field carries an accent-colored edge, the primary action is the accent-filled button at bottom right, and Cancel stays quiet.
- [ ] Open any other dialog (Properties, Open With, Network). Expected: the same surfaces and one clear primary button.
- [ ] Switch "Dialogs" to Classic in Settings > Appearance. Expected: new dialogs keep the theme's own styling instead.

## Hearth look, part 8: media player

- [ ] Select an audio or video file and let the inline player open in the right panel. Expected: a quiet card, one accent-filled Play button, and the progress bar filled with the accent color up to the play position.
- [ ] The transport buttons (previous, next, stop, loop, speed, subtitles, fullscreen) are quiet text buttons with gentle hover fills.
- [ ] Switch "Media player" to Classic in Settings > Appearance. Expected: the old card styling returns.

## Hearth look, part 9: music bar

- [ ] Play any audio file so the bottom music bar appears. Expected: a flat strip on the window color with one hairline above it, the track name bold and the folder quiet, accent-filled progress and volume, and round quiet transport buttons.
- [ ] Shuffle and repeat fill in gently when they are on.
- [ ] Switch "Music bar" to Classic in Settings > Appearance. Expected: the old bar returns.

## Hearth look, part 10: terminal panel

- [ ] Toggle the built-in terminal (Ctrl+\`). Expected: a flat strip with a hairline above, the output on a slightly lifted surface with a hairline border, and an input box that shows an accent edge when focused.
- [ ] The Clear / Ctrl+C / close buttons read as quiet text until hovered.
- [ ] Switch "Terminal" to Classic in Settings > Appearance. Expected: the old panel returns.

## Hearth look, part 11: settings window

- [ ] Open Settings. Expected: it follows the Hearth surfaces like every other dialog; the left navigation is one quiet list with a rounded selection, page titles stay bold, and Close is the single accent button.
- [ ] Search settings. Expected: the search field shows the accent edge while focused.
- [ ] Switch "Settings window" to Classic in Settings > Appearance. Expected: the window keeps the theme's own styling.

## Layout editor, milestone 1: edit mode and saved layouts

- [ ] Press Ctrl+Shift+E (or the "Layout editor" item in the More menu). Expected: a banner appears under the top bar and every movable region (top bar, sidebar, file area, right panel, status bar) gains a dashed outline.
- [ ] Drag the edges between the sidebar, file area and right panel. Expected: the panels resize, and the new widths persist across a restart.
- [ ] In the banner, press "Save current as..." and name it. Expected: the name appears in the dropdown. Change some widths, pick the layout, press Apply. Expected: the widths jump back.
- [ ] Export a layout, move the file to another machine, Import it there. Expected: it is saved under the file's name and applied at once.
- [ ] Press Reset. Expected: the shipping arrangement returns. Press Done. Expected: outlines and banner disappear.
- [ ] Settings > Appearance > Top Bar Elements: the "Layout Editor Toggle" entry hides the More-menu item. Settings > Shortcuts: "Layout Editor" can be rebound.

## Layout editor, milestone 2: drag to reorder

- [ ] Press Ctrl+Shift+E, then drag a top-bar group (nav buttons, location bar, view switcher, inspector toggle, search) left or right. Expected: it reorders live, and the order survives Done and a restart.
- [ ] Drag a sidebar section header (Places, Drives, Starred, Bookmarks) up or down. Expected: the sections reorder and the order survives a restart.
- [ ] Save a layout after reordering, change the order, then Apply the saved layout. Expected: the saved order comes back. Reset restores the shipping order.

## Startup speed

- [ ] Close NookFM completely and time a launch (`time nookfm` from a terminal, or a stopwatch). Expected: a usable window in about half a second on a warm start (roughly 400 ms on the development machine, headless); the first cold start after boot can take a little longer. It used to be 630 ms cold / 510 ms warm before this round.

## Background mode

- [ ] Settings > General > Background Mode: turn on "Keep running in the background for instant window opening", then restart NookFM once so it takes effect.
- [ ] Close the window. Expected: the process stays alive (`pgrep -af nookfm` shows it).
- [ ] Launch `nookfm` again. Expected: a window opens almost instantly, served by the resident process. Launch `nookfm ~/Pictures` (or any folder). Expected: that folder opens in a window.
- [ ] Run `nookfm --quit`. Expected: the resident process exits (`pgrep -af nookfm` shows nothing).
- [ ] Turn the setting off and restart. Expected: closing the last window exits the process as before.

## Live folders: no more Refresh

- [ ] With NookFM open on a folder, create a file in it from a terminal (`touch ~/test.txt`). Expected: it appears in the list by itself within a moment.
- [ ] Delete or rename that file from the terminal. Expected: the list follows without pressing Refresh.
- [ ] Paste, move or rename inside NookFM. Expected: the view is correct immediately, with no manual refresh.
- [ ] Open a second folder in Split View and change files there. Expected: both panes stay current.

## Tags and stars

- [ ] Right-click a file > Tags > Add Tag, give it a name. Expected: the Tags column fills in and the sidebar Tags section lists it with a count right away.
- [ ] Select many files and use Tags > Clear All Tags. Expected: it is instant, and the sidebar counts drop to nothing (this used to be slow and then left the view stale).
- [ ] Tag a file, then move it to another folder with NookFM (Cut + Paste). Expected: the tag moves with it, and the sidebar count stays the same.
- [ ] Star a file. Expected: Starred in the sidebar shows it; unstar and it leaves.

## Preview with Space

- [ ] Select a file and press Space. Expected: the preview window opens (images, video, audio, PDF, text).
- [ ] Settings > Shortcuts: the action is listed as "Preview (Space)" and can be rebound. After rebinding, the new key works and Space does not.
- [ ] Press Space with nothing selected. Expected: a quiet "Select a file to preview" note, not silence.

## Audio thumbnails

- [ ] Open a folder of music files in the icon or detailed view. Expected: each track shows its embedded cover art, or a small waveform when it has none, like videos and pictures do. Needs ffmpeg installed (it is an optional dependency).
- [ ] Select a track and press Space. Expected: the preview shows the same cover art next to the player and the track's metadata.
- [ ] Without ffmpeg, tracks fall back to the plain music icon instead of a broken thumbnail.

## A shorter context menu

- [ ] Right-click a file. Expected: one short column, with Copy as (Path / Filename / Hashes), Convert (formats, Compress, Conversion Options) and More (links, panes, git, bookmarks, permissions) as submenus. No second column spilling off the screen.
- [ ] Settings > Files & Folders > Context Menu: switch to "full". Expected: the old long flat list comes back.
- [ ] Star / Add to Favorites / Add Bookmark: each appears once, in its one sensible place.

## New > Link (web shortcuts)

- [ ] Right-click empty space > New > Link... Enter `https://github.com/linuxkiller9000/nookfm`. Expected: an item named nookfm appears, with a card naming the site and the path.
- [ ] Double-click it. Expected: the address opens in the default browser.
- [ ] Copy a URL from the browser and press Ctrl+V inside a folder. Expected: a link item is created there (no file is pasted).
- [ ] Paste plain text that is not a URL. Expected: nothing is created.

## Known gaps at this stage

The paru PKGBUILD (`packaging/aur`) and the local AUR-style repo script have landed and are covered by `tests/test_packaging.py`; `docs/PACKAGING.md` explains both install routes. Everything above this line has landed on the branch and gets tested in one pass.

## Music and startup after closing
1. Play a song in the music bar, then close the window. Run `pgrep -a mpv; pgrep -af nookfm`. Expected: no mpv, no nookfm.
2. Settings > Files/General > Music: "Stop music when NookFM closes" is on by default. NookFM does not start or talk to MPD, so a running MPD is never touched.
3. Turn on Background Mode, play a song, close the window. Expected: music stops. Turn the Music option off and repeat: music keeps playing until `nookfm --quit`.
4. Open NookFM again after each step. Expected: a window appears every time. A hung background process is replaced instead of swallowing the launch.
