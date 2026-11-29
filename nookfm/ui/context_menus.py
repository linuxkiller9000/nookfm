"""Context menus for files, folders, and empty canvas — every entry bound to real services."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMenu, QWidget

from nookfm.core.application import NookCoreApp
from nookfm.core.custom_actions import load_actions
from nookfm.filesystem.archives import archive_folder_name, available_archive_tools, detect_archive_format
from nookfm.filesystem.browser import FileEntry


class ContextMenuBuilder:
    """Constructs grouped, nice-l-styled context menus for files, folders, and empty space."""

    def __init__(self, core: NookCoreApp, handler: Any) -> None:
        self._core = core
        self._h = handler

    def show_menu(
        self,
        parent: QWidget,
        global_pos: QPoint,
        entries: list[FileEntry],
        current_dir: Path,
        special_mode: str = "",
        split_active: bool = False,
    ) -> None:
        menu = QMenu(parent)
        compact = self._compact()
        if not entries:
            if special_mode in ("trash", "recent"):
                self._build_special_empty_menu(menu, special_mode, current_dir)
            else:
                self._build_empty_menu(menu, current_dir, split_active=split_active)
        elif len(entries) == 1 and entries[0].is_dir:
            self._build_folder_menu(menu, entries[0], current_dir, split_active=split_active, compact=compact)
        elif all(e.is_dir for e in entries):
            self._build_multi_menu(menu, entries, current_dir, all_folders=True, split_active=split_active, compact=compact)
        elif len(entries) == 1:
            self._build_file_menu(menu, entries[0], current_dir, split_active=split_active, compact=compact)
        else:
            self._build_multi_menu(menu, entries, current_dir, all_folders=False, split_active=split_active, compact=compact)
        menu.exec(global_pos)

    def _compact(self) -> bool:
        """One short column by default; Settings > Files can ask for the full list."""
        return str(self._core.config.get("files.context_menu_style", "compact")) != "full"

    def _add_copy_as(self, menu: QMenu, entries: list) -> None:
        """Copy Path / Filename / Hashes, one quiet submenu."""
        sub = menu.addMenu("Copy as")
        sub.addAction("Path" if len(entries) == 1 else "Paths", lambda: self._h.copy_path_text(entries, full=True))
        if len(entries) == 1:
            sub.addAction("Filename", lambda: self._h.copy_path_text(entries, full=False))
            sub.addAction("Hashes (MD5 / SHA-1 / SHA-256)", lambda: self._h.show_hashes(entries[0]))

    def _add_convert_menu(self, menu: QMenu, entries: list, current_dir: Path) -> None:
        """Everything that changes a file's format, under one Convert submenu."""
        sub = menu.addMenu("Convert")
        self._add_convert_to_submenu(sub, entries, current_dir)
        self._add_archive_submenu(sub, entries, current_dir)
        sub.addAction("Conversion Options...", lambda: self._h.open_converter([e.path for e in entries]))

    def _add_quick_actions(self, menu: QMenu, entry: FileEntry, current_dir: Path) -> None:
        """The one action people reach for most, by file type, without a submenu."""
        if not bool(self._core.config.get("files.quick_actions", True)):
            return
        mime = str(getattr(entry, "mime_type", ""))
        if detect_archive_format(entry.path):
            arc = entry.path
            menu.addAction(
                f"Extract Here ({archive_folder_name(arc)}/)",
                lambda: self._h.extract_archive_here(arc, current_dir),
            )
        elif mime.startswith("audio/") and hasattr(self._h, "add_to_music_queue"):
            menu.addAction("Add to Queue", lambda: self._h.add_to_music_queue([entry.path]))
        elif mime.startswith("video/") and hasattr(self._h, "copy_video_details"):
            menu.addAction("Copy Video Details", lambda: self._h.copy_video_details(entry))
        elif (mime.startswith("text/") or mime in ("application/json", "application/xml", "application/x-yaml")) and hasattr(self._h, "copy_text_contents"):
            menu.addAction("Copy Text", lambda: self._h.copy_text_contents(entry))
        elif mime.startswith("image/") and hasattr(self._h, "copy_image_to_clipboard"):
            menu.addAction("Copy Image", lambda: self._h.copy_image_to_clipboard(entry))

    def _add_more_menu(self, menu: QMenu, entries: list, current_dir: Path, kind: str, split_active: bool) -> None:
        """The rest: links, panes, git, icons, bookmarks, permissions."""
        more = menu.addMenu("More")
        from nookfm.filesystem.custom_icons import get_custom_icon

        single = entries[0] if len(entries) == 1 else None
        if single is not None and not single.is_dir:
            more.addAction("Create Symbolic Link", lambda: self._h.create_symlink_for(single))
            if get_custom_icon(single.path, self._core.config) is not None:
                more.addAction("Reset Icon to Default", lambda: self._h.reset_icon([single]))
        if single is not None and single.is_dir:
            more.addAction("Open in New Window", lambda: self._h.open_new_window(single.path))
            more.addAction("Search Inside Folder...", lambda: self._h.search_inside(single.path))
            more.addAction("Calculate Folder Size", lambda: self._h.calculate_folder_size(single))
            if bool(self._core.config.get("files.disk_usage", True)):
                more.addAction("Disk Usage...", lambda: self._h.show_disk_usage(single.path))
            if bool(self._core.config.get("files.duplicate_finder", True)):
                more.addAction("Find Duplicate Files...", lambda: self._h.find_duplicates(single.path))
        if split_active:
            more.addAction("Copy to Other Pane", lambda: self._h.copy_to_other_pane(entries))
            more.addAction("Move to Other Pane", lambda: self._h.move_to_other_pane(entries))
        if single is not None and self._in_git_repo(single.path):
            more.addAction("Show Git Changes", lambda: self._h.show_git_diff(single))
        more.addSeparator()
        if single is not None:
            fav_label = "Remove from Favorites" if self._core.bookmarks.is_favorite(single.path) else "Add to Favorites"
            more.addAction(fav_label, lambda: self._core.bookmarks.toggle_favorite(single.path))
            more.addAction("Add Bookmark", lambda: self._core.bookmarks.add(single.path, kind="bookmark"))
            more.addSeparator()
            more.addAction("Permissions...", lambda: self._h.show_properties(single, tab=1))
            more.addAction("Properties", lambda: self._h.show_properties(single, tab=0))
        self._add_custom_actions_menu(more, entries, current_dir)
        self._append_plugin_actions(more, entries, current_dir, kind)

    def _build_special_empty_menu(self, menu: QMenu, special_mode: str, current_dir: Path) -> None:
        if special_mode == "trash":
            menu.addAction("Empty Trash", self._h.empty_trash)
            menu.addAction("Refresh Trash", self._h.refresh)
            menu.addSeparator()
            menu.addAction("Return to Home Folder", lambda: self._h.navigate_to(Path.home()))
        else:
            menu.addAction("Refresh Recent Items", self._h.refresh)
            menu.addAction("Open Terminal Here", lambda: self._h.open_terminal(current_dir))
            menu.addAction("Customize View & Settings...", self._h.open_settings)

    def _add_tags_menu(self, menu: QMenu, entries: list) -> None:
        if not bool(self._core.config.get("files.tags_enabled", True)) or not entries:
            return
        from nookfm.filesystem import tags as tags_mod

        starred = tags_mod.is_starred(entries[0].path, self._core.config) if len(entries) == 1 else False
        label = "Unstar" if starred else ("Star" if len(entries) == 1 else f"Star {len(entries)} Items")
        menu.addAction(label, lambda: self._h.toggle_star_entries(entries))
        tags_menu = menu.addMenu("Tags")
        tags_menu.addAction("Add Tag...", lambda: self._h.add_tag_to_entries(entries))
        existing = tags_mod.all_tags(self._core.config)
        if existing:
            tags_menu.addSeparator()
            for tag, count in existing.items():
                act = tags_menu.addAction(f"{tag}  ({count})")
                act.triggered.connect(lambda _=False, t=tag: self._h.add_tag_to_entries_named(entries, t))
        if len(entries) == 1:
            current = tags_mod.get_tags(entries[0].path, self._core.config)
            removable = [t for t in current if t != tags_mod.STAR_TAG]
            if removable:
                tags_menu.addSeparator()
                for tag in removable:
                    act = tags_menu.addAction(f"Remove tag '{tag}'")
                    act.triggered.connect(lambda _=False, t=tag: self._h.remove_tag_from_entries(entries, t))
        if any(tags_mod.get_tags(e.path, self._core.config) for e in entries):
            tags_menu.addSeparator()
            tags_menu.addAction("Clear All Tags", lambda: self._h.clear_tags(entries))

    def _build_file_menu_compact(self, menu: QMenu, entry: FileEntry, current_dir: Path, split_active: bool) -> None:
        """One short column: the everyday actions first, everything else one level down."""
        menu.addAction("Open", lambda: self._h.open_entry(entry))
        self._add_link_external(menu, entry)
        if str(getattr(entry, "mime_type", "")).startswith("audio/") and hasattr(self._h, "play_in_music_bar"):
            menu.addAction("Play in Music Bar", lambda: self._h.play_in_music_bar([entry.path]))
        self._add_quick_actions(menu, entry, current_dir)
        open_with = menu.addMenu("Open With")
        apps = self._core.mime.apps_for_mime(entry.mime_type)
        if apps:
            for app in apps[:12]:
                open_with.addAction(app.name, lambda a=app: self._core.mime.launch_app(a, [entry.path]))
            open_with.addSeparator()
        open_with.addAction("Choose Application...", lambda: self._h.choose_open_with([entry]))
        menu.addAction("Preview (Space)", lambda: self._h.quick_preview(entry))
        menu.addAction("Open in New Tab", lambda: self._h.open_in_new_tab(entry.path.parent))
        menu.addAction("Open Containing Folder", lambda: self._h.navigate_to(entry.path.parent))

        menu.addSeparator()
        menu.addAction("Cut", lambda: self._h.cut_entries([entry]))
        menu.addAction("Copy", lambda: self._h.copy_entries([entry]))
        if self._core.clipboard.has_paths():
            menu.addAction("Paste into Current Folder", self._h.paste_into_current)
        menu.addAction("Rename", lambda: self._h.rename_entry(entry))
        menu.addAction("Duplicate", lambda: self._h.duplicate_entries([entry]))

        menu.addSeparator()
        self._add_tags_menu(menu, [entry])
        menu.addAction("Change Icon...", lambda: self._h.change_icon([entry]))

        menu.addSeparator()
        menu.addAction("Move to Trash", lambda: self._h.trash_entries([entry]))
        menu.addAction("Delete Permanently...", lambda: self._h.delete_entries([entry]))

        menu.addSeparator()
        self._add_convert_menu(menu, [entry], current_dir)
        self._add_copy_as(menu, [entry])
        self._add_more_menu(menu, [entry], current_dir, "file", split_active)

    def _build_folder_menu_compact(self, menu: QMenu, entry: FileEntry, current_dir: Path, split_active: bool) -> None:
        menu.addAction("Open", lambda: self._h.open_entry(entry))
        menu.addAction("Open in New Tab", lambda: self._h.open_in_new_tab(entry.path))
        menu.addAction("Open in Terminal", lambda: self._h.open_terminal(entry.path))

        menu.addSeparator()
        menu.addAction("Cut", lambda: self._h.cut_entries([entry]))
        menu.addAction("Copy", lambda: self._h.copy_entries([entry]))
        if self._core.clipboard.has_paths():
            menu.addAction("Paste into Folder", lambda: self._h.paste_into_folder(entry.path))
        menu.addAction("Rename", lambda: self._h.rename_entry(entry))
        menu.addAction("Duplicate", lambda: self._h.duplicate_entries([entry]))

        menu.addSeparator()
        self._add_tags_menu(menu, [entry])
        menu.addSeparator()
        menu.addAction("Move to Trash", lambda: self._h.trash_entries([entry]))
        menu.addAction("Delete Permanently...", lambda: self._h.delete_entries([entry]))

        menu.addSeparator()
        self._add_convert_menu(menu, [entry], current_dir)
        self._add_copy_as(menu, [entry])
        self._add_more_menu(menu, [entry], current_dir, "folder", split_active)

    def _build_multi_menu_compact(
        self,
        menu: QMenu,
        entries: list[FileEntry],
        current_dir: Path,
        all_folders: bool,
        split_active: bool,
    ) -> None:
        count = len(entries)
        menu.addAction(f"Cut {count} Items", lambda: self._h.cut_entries(entries))
        menu.addAction(f"Copy {count} Items", lambda: self._h.copy_entries(entries))
        if self._core.clipboard.has_paths():
            menu.addAction("Paste into Current Folder", self._h.paste_into_current)
        menu.addSeparator()
        self._add_tags_menu(menu, entries)
        menu.addSeparator()
        menu.addAction("Batch Rename...", lambda: self._h.batch_rename(entries))
        menu.addAction("Batch Move / Copy / Chmod...", lambda: self._h.open_batch_actions([e.path for e in entries]))
        if (
            len(entries) == 2
            and not any(e.is_dir for e in entries)
            and bool(self._core.config.get("files.compare_files", True))
        ):
            menu.addAction("Compare Files", lambda: self._h.compare_files(entries))
        menu.addSeparator()
        menu.addAction(f"Move {count} Items to Trash", lambda: self._h.trash_entries(entries))
        menu.addAction("Delete Permanently...", lambda: self._h.delete_entries(entries))
        menu.addSeparator()
        self._add_convert_menu(menu, entries, current_dir)
        self._add_copy_as(menu, entries)
        self._add_more_menu(menu, entries, current_dir, "folder" if all_folders else "file", split_active)

    def _add_link_external(self, menu: QMenu, entry: FileEntry) -> None:
        from nookfm.previews.cards import is_link_file

        if is_link_file(entry.path) and hasattr(self._h, "open_link_external"):
            menu.addAction("Open in External Browser", lambda: self._h.open_link_external(entry.path))

    def _build_file_menu(self, menu: QMenu, entry: FileEntry, current_dir: Path, split_active: bool = False, compact: bool = True) -> None:
        if compact:
            self._build_file_menu_compact(menu, entry, current_dir, split_active)
            return
        menu.addAction("Open", lambda: self._h.open_entry(entry))
        self._add_link_external(menu, entry)
        if str(getattr(entry, "mime_type", "")).startswith("audio/") and hasattr(self._h, "play_in_music_bar"):
            menu.addAction("Play in Music Bar", lambda: self._h.play_in_music_bar([entry.path]))

        open_with = menu.addMenu("Open With")
        apps = self._core.mime.apps_for_mime(entry.mime_type)
        if apps:
            for app in apps[:12]:
                open_with.addAction(app.name, lambda a=app: self._core.mime.launch_app(a, [entry.path]))
            open_with.addSeparator()
        open_with.addAction("Choose Application...", lambda: self._h.choose_open_with([entry]))

        menu.addAction("Open in New Tab", lambda: self._h.open_in_new_tab(entry.path.parent))
        menu.addAction("Open Containing Folder", lambda: self._h.navigate_to(entry.path.parent))
        menu.addAction("Preview (Space)", lambda: self._h.quick_preview(entry))

        menu.addSeparator()
        menu.addAction("Cut", lambda: self._h.cut_entries([entry]))
        menu.addAction("Copy", lambda: self._h.copy_entries([entry]))
        if split_active:
            menu.addAction("Copy to Other Pane", lambda: self._h.copy_to_other_pane([entry]))
            menu.addAction("Move to Other Pane", lambda: self._h.move_to_other_pane([entry]))
        if self._core.clipboard.has_paths():
            menu.addAction("Paste into Current Folder", self._h.paste_into_current)
        menu.addAction("Duplicate", lambda: self._h.duplicate_entries([entry]))
        menu.addAction("Rename", lambda: self._h.rename_entry(entry))
        menu.addAction("Create Symbolic Link", lambda: self._h.create_symlink_for(entry))

        from nookfm.filesystem.custom_icons import get_custom_icon

        self._add_tags_menu(menu, [entry])
        menu.addAction("Change Icon...", lambda: self._h.change_icon([entry]))
        if get_custom_icon(entry.path, self._core.config) is not None:
            menu.addAction("Reset Icon to Default", lambda: self._h.reset_icon([entry]))

        menu.addSeparator()
        menu.addAction("Move to Trash", lambda: self._h.trash_entries([entry]))
        menu.addAction("Delete Permanently...", lambda: self._h.delete_entries([entry]))

        menu.addSeparator()
        if self._in_git_repo(entry.path):
            menu.addAction("Show Git Changes", lambda: self._h.show_git_diff(entry))
        self._add_archive_submenu(menu, [entry], current_dir)
        self._add_convert_to_submenu(menu, [entry], current_dir)
        menu.addAction("Conversion Options...", lambda: self._h.open_converter([entry.path]))
        menu.addAction("Compute Hashes (MD5/SHA-1/SHA-256)", lambda: self._h.show_hashes(entry))

        menu.addSeparator()
        menu.addAction("Copy Path", lambda: self._h.copy_path_text([entry], full=True))
        menu.addAction("Copy Filename", lambda: self._h.copy_path_text([entry], full=False))
        fav_label = "Remove from Favorites" if self._core.bookmarks.is_favorite(entry.path) else "Add to Favorites"
        menu.addAction(fav_label, lambda: self._core.bookmarks.toggle_favorite(entry.path))
        menu.addAction("Add Bookmark", lambda: self._core.bookmarks.add(entry.path, kind="bookmark"))

        menu.addSeparator()
        menu.addAction("Permissions...", lambda: self._h.show_properties(entry, tab=1))
        menu.addAction("Properties", lambda: self._h.show_properties(entry, tab=0))

        self._add_custom_actions_menu(menu, [entry], current_dir)
        self._append_plugin_actions(menu, [entry], current_dir, "file")

    def _build_folder_menu(self, menu: QMenu, entry: FileEntry, current_dir: Path, split_active: bool = False, compact: bool = True) -> None:
        if compact:
            self._build_folder_menu_compact(menu, entry, current_dir, split_active)
            return
        menu.addAction("Open", lambda: self._h.open_entry(entry))
        menu.addAction("Open in New Tab", lambda: self._h.open_in_new_tab(entry.path))
        menu.addAction("Open in Other Pane", lambda: self._h.open_in_other_pane(entry.path))
        menu.addAction("Open in Terminal", lambda: self._h.open_terminal(entry.path))
        menu.addAction("Open in New Window", lambda: self._h.open_new_window(entry.path))
        menu.addAction("Search Inside Folder...", lambda: self._h.search_inside(entry.path))

        menu.addSeparator()
        menu.addAction("Cut", lambda: self._h.cut_entries([entry]))
        menu.addAction("Copy", lambda: self._h.copy_entries([entry]))
        if split_active:
            menu.addAction("Copy to Other Pane", lambda: self._h.copy_to_other_pane([entry]))
            menu.addAction("Move to Other Pane", lambda: self._h.move_to_other_pane([entry]))
        if self._core.clipboard.has_paths():
            menu.addAction("Paste into Folder", lambda: self._h.paste_into_folder(entry.path))
        menu.addAction("Duplicate", lambda: self._h.duplicate_entries([entry]))
        menu.addAction("Rename", lambda: self._h.rename_entry(entry))

        menu.addSeparator()
        menu.addAction("Move to Trash", lambda: self._h.trash_entries([entry]))
        menu.addAction("Delete Permanently...", lambda: self._h.delete_entries([entry]))

        menu.addSeparator()
        self._add_archive_submenu(menu, [entry], current_dir)
        menu.addAction("Convert Supported Contents in ffc...", lambda: self._h.convert_folder_contents(entry.path))
        menu.addAction("Calculate Folder Size", lambda: self._h.calculate_folder_size(entry))
        menu.addSeparator()
        self._add_tags_menu(menu, [entry])

        menu.addSeparator()
        menu.addAction("Add Bookmark", lambda: self._core.bookmarks.add(entry.path, kind="bookmark"))
        fav_label = "Remove from Favorites" if self._core.bookmarks.is_favorite(entry.path) else "Add to Favorites"
        menu.addAction(fav_label, lambda: self._core.bookmarks.toggle_favorite(entry.path))
        menu.addAction("Copy Path", lambda: self._h.copy_path_text([entry], full=True))

        menu.addSeparator()
        menu.addAction("Permissions...", lambda: self._h.show_properties(entry, tab=1))
        menu.addAction("Properties", lambda: self._h.show_properties(entry, tab=0))

        self._add_custom_actions_menu(menu, [entry], current_dir)
        self._append_plugin_actions(menu, [entry], current_dir, "folder")

    def _build_multi_menu(
        self,
        menu: QMenu,
        entries: list[FileEntry],
        current_dir: Path,
        all_folders: bool,
        split_active: bool = False,
        compact: bool = True,
    ) -> None:
        if compact:
            self._build_multi_menu_compact(menu, entries, current_dir, all_folders, split_active)
            return
        menu.addAction("Batch Rename...", lambda: self._h.batch_rename(entries))
        menu.addAction("Batch Move / Copy / Chmod...", lambda: self._h.open_batch_actions([e.path for e in entries]))
        self._add_tags_menu(menu, entries)
        menu.addSeparator()
        menu.addAction(f"Cut ({len(entries)} items)", lambda: self._h.cut_entries(entries))
        menu.addAction(f"Copy ({len(entries)} items)", lambda: self._h.copy_entries(entries))
        if split_active:
            menu.addAction(f"Copy {len(entries)} Items to Other Pane", lambda: self._h.copy_to_other_pane(entries))
            menu.addAction(f"Move {len(entries)} Items to Other Pane", lambda: self._h.move_to_other_pane(entries))
        menu.addAction("Duplicate", lambda: self._h.duplicate_entries(entries))
        menu.addSeparator()
        menu.addAction(f"Move {len(entries)} Items to Trash", lambda: self._h.trash_entries(entries))
        menu.addAction("Delete Permanently...", lambda: self._h.delete_entries(entries))
        menu.addSeparator()
        self._add_archive_submenu(menu, entries, current_dir)
        self._add_convert_to_submenu(menu, entries, current_dir)
        menu.addAction("Conversion Options...", lambda: self._h.open_converter([e.path for e in entries]))
        menu.addAction("Copy Paths", lambda: self._h.copy_path_text(entries, full=True))
        self._add_custom_actions_menu(menu, entries, current_dir)
        self._append_plugin_actions(menu, entries, current_dir, "folder" if all_folders else "file")

    def _build_empty_menu(self, menu: QMenu, current_dir: Path, split_active: bool = False) -> None:
        new_menu = menu.addMenu("New")
        new_menu.addAction("Folder...", lambda: self._h.create_new_folder(current_dir))
        new_menu.addAction("File...", lambda: self._h.create_new_file(current_dir))
        new_menu.addAction("Link...", lambda: self._h.create_link_here(current_dir))
        new_menu.addAction("Desktop Launcher...", lambda: self._h.create_new_launcher(current_dir))

        menu.addSeparator()
        act_paste = menu.addAction("Paste", lambda: self._h.paste_into_folder(current_dir))
        act_paste.setToolTip("Paste files, or a web address as a link item")
        menu.addAction("Refresh", self._h.refresh)
        menu.addAction("Select All", self._h.select_all)
        menu.addAction("Invert Selection", self._h.invert_selection)
        menu.addAction("Select by Pattern...", self._h.select_by_pattern)
        if bool(self._core.config.get("files.disk_usage", True)):
            menu.addAction("Disk Usage Here...", lambda: self._h.show_disk_usage(current_dir))
        if bool(self._core.config.get("files.duplicate_finder", True)):
            menu.addAction("Find Duplicate Files Here...", lambda: self._h.find_duplicates(current_dir))

        menu.addSeparator()
        split_label = "Close Split View" if split_active else "Open Split View (F3)"
        menu.addAction(split_label, self._h.toggle_split_view)
        if split_active:
            menu.addAction("Swap Split Panes", self._h.swap_panes)

        group_menu = menu.addMenu("Group By")
        current_group = str(self._core.config.get("files.group_by", "none"))
        for gid, glabel in (("none", "Nothing (one flat list)"), ("type", "Type"), ("date", "Date modified"),
                            ("size", "Size"), ("name", "First letter")):
            act = group_menu.addAction(glabel, lambda _=False, g=gid: self._h.set_group_by(g))
            act.setCheckable(True)
            act.setChecked(current_group == gid)

        view_menu = menu.addMenu("View Mode")
        for mid, label in (
            ("grid", "Grid / Icons"),
            ("detailed", "Detailed List"),
            ("compact", "Compact List"),
            ("gallery", "Gallery"),
            ("media", "Media (photos and videos)"),
            ("column", "Column Browser"),
            ("tree", "Tree View"),
        ):
            view_menu.addAction(label, lambda m=mid: self._h.set_view_mode(m))

        sort_menu = menu.addMenu("Sort By")
        for key, label in (("name", "Name"), ("size", "Size"), ("type", "Type"), ("modified", "Modified Date")):
            sort_menu.addAction(label, lambda k=key: self._h.set_sort(k))
        sort_menu.addSeparator()
        sort_menu.addAction("Toggle Ascending / Descending", self._h.toggle_sort_order)

        act_hidden = menu.addAction("Show Hidden Files")
        act_hidden.setCheckable(True)
        act_hidden.setChecked(bool(self._core.config.get("files.show_hidden", False)))
        act_hidden.triggered.connect(self._h.toggle_hidden)

        menu.addSeparator()
        menu.addAction("Open Terminal Here", lambda: self._h.open_terminal(current_dir))
        menu.addAction("Search This Folder...", lambda: self._h.search_inside(current_dir))
        menu.addAction("Customize View & Settings...", self._h.open_settings)

        self._append_plugin_actions(menu, [], current_dir, "empty")


    def _in_git_repo(self, path: Path) -> bool:
        from nookfm.git.status import find_repo_root

        return find_repo_root(path) is not None

    def _add_convert_to_submenu(self, menu: QMenu, entries: list[FileEntry], current_dir: Path) -> None:
        """One click, one format, done: only the formats this file can become."""
        if not entries:
            return
        per_entry = [self._core.conversions.related_targets(e.path) for e in entries if not e.is_dir]
        if not per_entry:
            return
        common = [t for t in per_entry[0] if all(t in other for other in per_entry[1:])]
        if not common:
            return
        sub = menu.addMenu(f"Convert to ({len(entries)} file(s))" if len(entries) > 1 else "Convert to")
        for fmt in common:
            label = self._core.conversions.QUICK_FORMAT_LABELS.get(fmt, fmt.upper())
            sub.addAction(f"{label}  (.{fmt})", lambda f=fmt: self._h.quick_convert(entries, f))

    def _add_custom_actions_menu(self, menu: QMenu, entries: list[FileEntry], current_dir: Path) -> None:
        """Thunar-style user commands, filtered to the selection's extensions."""
        paths = [e.path for e in entries]
        actions = [a for a in load_actions(self._core.config) if a.matches_selection(paths)]
        sub = menu.addMenu("Custom Actions")
        for action in actions:
            sub.addAction(action.name, lambda a=action: self._h.run_custom_action(a, entries))
        if actions:
            sub.addSeparator()
        sub.addAction("Edit Custom Actions...", lambda: self._h.edit_custom_actions())

    def _add_archive_submenu(self, menu: QMenu, entries: list[FileEntry], current_dir: Path) -> None:
        if len(entries) == 1 and detect_archive_format(entries[0].path):
            arc = entries[0].path
            folder_name = archive_folder_name(arc)
            menu.addAction(f"Extract Here ({folder_name}/)", lambda: self._h.extract_archive_here(arc, current_dir))
            menu.addAction("Extract to Folder...", lambda: self._h.extract_archive_to_folder(arc))

        comp = menu.addMenu("Compress")
        tools = available_archive_tools()
        for fmt in ("zip", "tar.gz", "tar.xz", "tar", "7z"):
            if tools.get(fmt, False):
                comp.addAction(f"Create .{fmt} Archive", lambda f=fmt: self._h.compress_entries(entries, f))

    def _append_plugin_actions(self, menu: QMenu, entries: list[FileEntry], current_dir: Path, target_kind: str) -> None:
        actions = self._core.plugins.context_actions(target_kind)
        if not actions:
            return
        menu.addSeparator()
        p_menu = menu.addMenu("Plugins")
        for act in actions:
            p_menu.addAction(act.label, lambda a=act: a.callback(entries, current_dir))
