"""Integration tests for filesystem operations, trash, permissions, and safe archives."""

from __future__ import annotations

import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from nookfm.filesystem.archives import (
    UnsafeArchiveError,
    archive_folder_name,
    create_archive,
    extract_archive,
    extract_here,
    list_archive,
    resolve_extract_here_dir,
)
from nookfm.filesystem.batch import (
    RenameRule,
    execute_batch_chmod,
    execute_batch_rename,
    execute_batch_symlinks,
    plan_batch_rename,
    plan_batch_transfer,
)
from nookfm.filesystem.browser import DirectoryBrowser
from nookfm.filesystem.clipboard import ClipboardService
from nookfm.filesystem.mime import MimeService
from nookfm.filesystem.operations import ConflictAction, FileOperationsService
from nookfm.filesystem.permissions import apply_mode, read_permissions, set_executable
from nookfm.filesystem.trash import TrashService


class TestFilesystemAndArchives(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nookfm_test_fs_")
        self.root = Path(self._tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.trash = TrashService(trash_root=self.root / "trash")
        self.ops = FileOperationsService(self.trash)
        self.mime = MimeService()
        self.browser = DirectoryBrowser(self.mime)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_browse_sort_hidden_and_folder_stats(self) -> None:
        (self.work / "b_file.txt").write_text("hello", encoding="utf-8")
        (self.work / "a_file.py").write_text("print(1)\n", encoding="utf-8")
        (self.work / ".secret").write_text("hidden", encoding="utf-8")
        sub = self.work / "sub_dir"
        sub.mkdir()
        (sub / "inner.bin").write_bytes(b"1234567890")

        no_hidden = self.browser.list_directory(self.work, show_hidden=False, folders_first=True)
        self.assertEqual([e.name for e in no_hidden], ["sub_dir", "a_file.py", "b_file.txt"])

        with_hidden = self.browser.list_directory(self.work, show_hidden=True, sort_by="size", ascending=False, folders_first=False)
        self.assertEqual(len(with_hidden), 4)

        total_b, f_cnt, d_cnt = self.browser.calculate_folder_stats(self.work)
        self.assertEqual(f_cnt, 4)
        self.assertEqual(d_cnt, 1)
        self.assertGreaterEqual(total_b, 30)

        # Fast scan skips magic-byte file opens; single-item inspection sniffs header
        extless = self.work / "README_NOEXT"
        extless.write_text("plain text body", encoding="utf-8")
        self.assertEqual(self.mime.detect_mime(extless, sniff_bytes=False), "application/octet-stream")
        self.assertEqual(self.mime.detect_mime(extless, sniff_bytes=True), "text/plain")

        # Bounded preview stats stop cleanly at max_entries
        _, capped_f, capped_d = self.browser.calculate_folder_stats(self.work, max_entries=2)
        self.assertLessEqual(capped_f + capped_d, 2)

    def test_copy_move_conflict_duplicate_rename_and_trash(self) -> None:
        src = self.ops.create_file(self.work, "note.txt", "v1")
        dst_dir = self.ops.create_folder(self.work, "dest")

        copied = self.ops.copy_items([src], dst_dir, conflict_action=ConflictAction.RENAME)
        self.assertEqual(len(copied), 1)
        self.assertTrue((dst_dir / "note.txt").is_file())

        # Second copy with RENAME produces "note (1).txt"
        copied2 = self.ops.copy_items([src], dst_dir, conflict_action=ConflictAction.RENAME)
        self.assertEqual(copied2[0].name, "note (1).txt")

        # Duplicate & rename
        dups = self.ops.duplicate([src])
        self.assertTrue(dups[0].exists())
        renamed = self.ops.rename(dups[0], "note_renamed.txt")
        self.assertEqual(renamed.name, "note_renamed.txt")

        # Batch rename
        self.ops.batch_rename([renamed], prefix="doc_", add_numbering=True, start_number=5)
        self.assertTrue((self.work / "doc_note_renamed_005.txt").is_file())

        # Trash and restore
        self.ops.trash_items([src])
        self.assertFalse(src.exists())
        trashed = self.trash.list_items()
        self.assertEqual(len(trashed), 1)
        restored_path = self.trash.restore(trashed[0])
        self.assertTrue(restored_path.exists())

        # Permanent delete
        self.ops.delete_permanently([restored_path])
        self.assertFalse(restored_path.exists())

    def test_permissions_symlink_launcher_hashes_and_clipboard(self) -> None:
        f = self.ops.create_file(self.work, "script.sh", "#!/bin/sh\necho hi\n")
        apply_mode(f, 0o644)
        info = read_permissions(f)
        self.assertEqual(info.octal_str, "0644")
        self.assertFalse(info.is_executable)

        set_executable(f, True)
        self.assertTrue(read_permissions(f).is_executable)

        link = self.ops.create_symlink(f, self.work / "script_link.sh")
        self.assertTrue(link.is_symlink())

        launcher = self.ops.create_desktop_launcher(self.work, "My Tool", "/usr/bin/true")
        self.assertTrue(launcher.name.endswith(".desktop"))

        hashes = self.ops.compute_hashes(f)
        self.assertEqual(len(hashes["sha256"]), 64)

        cb = ClipboardService()
        cb.copy_paths([f], cut=True)
        payload = cb.get_paths()
        self.assertEqual(payload.paths, [f])
        self.assertTrue(payload.is_cut)

    def test_archive_create_extract_and_path_traversal_block(self) -> None:
        data_dir = self.ops.create_folder(self.work, "packme")
        (data_dir / "hello.txt").write_text("archive content", encoding="utf-8")

        for fmt in ("zip", "tar.gz", "tar.xz"):
            arc_path = self.work / f"bundle.{fmt}"
            create_archive([data_dir], arc_path, fmt)
            self.assertTrue(arc_path.is_file())
            members = list_archive(arc_path)
            self.assertTrue(any("hello.txt" in m.name for m in members))

            out_dir = self.work / f"out_{fmt.replace('.', '_')}"
            extract_archive(arc_path, out_dir)
            self.assertEqual((out_dir / "packme" / "hello.txt").read_text(encoding="utf-8"), "archive content")

        # Verify path traversal zip is rejected
        evil_zip = self.work / "evil.zip"
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr("../../outside.txt", "pwned")
        with self.assertRaises(UnsafeArchiveError):
            extract_archive(evil_zip, self.work / "safe_dest")

    def test_extract_here_creates_matching_archive_folder_and_disambiguates(self) -> None:
        self.assertEqual(archive_folder_name(Path("project.zip")), "project")
        self.assertEqual(archive_folder_name(Path("backup.tar.gz")), "backup")
        self.assertEqual(archive_folder_name(Path("bundle.tar.xz")), "bundle")

        payload = self.ops.create_folder(self.work, "src_data")
        (payload / "readme.txt").write_text("inside", encoding="utf-8")
        arc = self.work / "release_v1.zip"
        create_archive([payload], arc, "zip")

        dest = extract_here(arc, self.work)
        self.assertEqual(dest, self.work / "release_v1")
        self.assertEqual((dest / "src_data" / "readme.txt").read_text(encoding="utf-8"), "inside")

        # Extracting again when release_v1/ is non-empty creates release_v1 (1)/
        dest2 = resolve_extract_here_dir(arc, self.work)
        self.assertEqual(dest2, self.work / "release_v1 (1)")

    def test_batch_actions_rename_move_copy_symlinks_and_chmod(self) -> None:
        f1 = self.ops.create_file(self.work, "My Photo A.jpg", "a")
        f2 = self.ops.create_file(self.work, "My Photo B.jpg", "b")

        # Bulk rename with snake_case + prefix + numbering
        rule = RenameRule(
            find_text=r"Photo\s+",
            replace_text="shot_",
            use_regex=True,
            case_mode="snake",
            prefix="trip_",
            add_numbering=True,
            start_number=10,
            zero_pad=2,
        )
        preview = plan_batch_rename([f1, f2], rule)
        self.assertEqual([r.destination.name for r in preview], ["trip_my_shot_a_10.jpg", "trip_my_shot_b_11.jpg"])

        renamed_pairs = execute_batch_rename([f1, f2], rule)
        new_files = [dst for _, dst in renamed_pairs]
        self.assertTrue(all(p.is_file() for p in new_files))

        # Two-phase swap rename safety (A -> B, B -> A)
        swap_a = self.ops.create_file(self.work, "swap_1.txt", "one")
        swap_b = self.ops.create_file(self.work, "swap_2.txt", "two")
        swap_rule = RenameRule(find_text="swap_1", replace_text="TMP")
        execute_batch_rename([swap_a], swap_rule)
        # Simultaneous cross-name swap via regex backreference/replacement
        a2 = self.work / "TMP.txt"
        execute_batch_rename([a2, swap_b], RenameRule(find_text=r"(TMP|swap_2)", replace_text="renamed", use_regex=True))
        self.assertTrue((self.work / "renamed.txt").is_file())
        self.assertTrue((self.work / "renamed (1).txt").is_file())

        # Bulk copy & move planning (including self-nesting guard and conflict auto-rename)
        sub = self.ops.create_folder(self.work, "batch_dest")
        nested = self.ops.create_folder(sub, "inside")
        self.ops.create_file(sub, new_files[0].name, "existing")

        copy_plan = plan_batch_transfer(new_files, sub, "copy", ConflictAction.RENAME)
        self.assertEqual(copy_plan[0].destination.name, f"{new_files[0].stem} (1){new_files[0].suffix}")
        self.assertEqual(copy_plan[1].destination.name, new_files[1].name)

        bad_move = plan_batch_transfer([sub], nested, "move", ConflictAction.RENAME)
        self.assertEqual(bad_move[0].status, "error")

        # Execute bulk copy -> verify both sources and copies exist
        copied = self.ops.copy_items(new_files, sub, conflict_action=ConflictAction.RENAME)
        self.assertEqual(len(copied), 2)
        self.assertTrue(all(p.exists() for p in new_files))

        # Execute bulk move into move_dir
        move_dir = self.ops.create_folder(self.work, "moved_here")
        moved = self.ops.move_items(new_files, move_dir, conflict_action=ConflictAction.RENAME)
        self.assertTrue(all(p.exists() for p in moved))
        self.assertFalse(any(p.exists() for p in new_files))

        # Batch symlinks + chmod
        sym_dir = self.ops.create_folder(self.work, "links")
        links = execute_batch_symlinks(self.ops, moved, sym_dir)
        self.assertEqual(len(links), 2)
        self.assertTrue(all(l.is_symlink() for l in links))

        cnt = execute_batch_chmod(moved, 0o755)
        self.assertEqual(cnt, 2)
        self.assertTrue(all(read_permissions(p).is_executable for p in moved))


if __name__ == "__main__":
    unittest.main()
