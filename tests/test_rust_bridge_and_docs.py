"""Verification tests for the Rust core bridge, PyO3 export parity, and changelog/plugin docs."""

from __future__ import annotations

import os
import re
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from nookfm import __version__
from nookfm.core import rust_bridge
from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.filesystem.archives import create_archive, extract_archive, list_archive
from nookfm.filesystem.batch import (
    RenameRule,
    apply_rename_rule,
    execute_batch_rename,
    plan_batch_rename,
    plan_batch_transfer,
)
from nookfm.filesystem.browser import DirectoryBrowser
from nookfm.filesystem.mime import MimeService
from nookfm.filesystem.operations import ConflictAction, FileOperationsService
from nookfm.filesystem.trash import TrashService
from nookfm.previews.images import inspect_image
from nookfm.previews.text import read_text_preview
from nookfm.search.engine import SSearchEngine
from nookfm.search.filters import SearchMode, SearchQuery

REPO_ROOT = Path(__file__).resolve().parent.parent
RUST_CRATE = REPO_ROOT / "rust" / "nookfm_rs"


class TestRustCoreParityAndDocs(unittest.TestCase):
    def test_cargo_manifest_pyproject_and_pkgbuild_match(self) -> None:
        cargo_text = (RUST_CRATE / "Cargo.toml").read_text(encoding="utf-8")
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        pkgbuild_text = (REPO_ROOT / "packaging" / "arch" / "PKGBUILD").read_text(encoding="utf-8")
        srcinfo_text = (REPO_ROOT / "packaging" / "arch" / ".SRCINFO").read_text(encoding="utf-8")

        self.assertFalse((REPO_ROOT / "PKGBUILD").exists(), "Stale root PKGBUILD should be moved to packaging/arch/")
        self.assertIn('name = "_nookfm_rs"', cargo_text)
        self.assertIn('crate-type = ["cdylib"]', cargo_text)
        self.assertIn(f'version = "{__version__}"', cargo_text)
        self.assertIn('module-name = "nookfm._nookfm_rs"', pyproject_text)
        self.assertIn(f'version = "{__version__}"', pyproject_text)
        self.assertIn(f"pkgver={__version__}", pkgbuild_text)
        self.assertIn(f"pkgver = {__version__}", srcinfo_text)
        self.assertIn("'rust'", pkgbuild_text)
        self.assertIn("'python-maturin'", pkgbuild_text)
        self.assertTrue((REPO_ROOT / "scripts" / "build_rust.sh").is_file())
        self.assertTrue((REPO_ROOT / "build.sh").is_file())

    def test_rust_sources_balanced_braces_and_all_py_calls_exported(self) -> None:
        src_dir = RUST_CRATE / "src"
        rs_files = sorted(src_dir.glob("*.rs"))
        self.assertGreaterEqual(len(rs_files), 10)

        for rs_file in rs_files:
            content = rs_file.read_text(encoding="utf-8")
            self.assertEqual(
                content.count("{"),
                content.count("}"),
                f"Unbalanced curly braces in {rs_file.name}",
            )
            self.assertEqual(
                content.count("("),
                content.count(")"),
                f"Unbalanced parentheses in {rs_file.name}",
            )

        lib_rs = (src_dir / "lib.rs").read_text(encoding="utf-8")
        self.assertIn("fn _nookfm_rs(", lib_rs)

        exported_funcs = set(re.findall(r"wrap_pyfunction!\((?:[a-z_]+::)?([a-zA-Z0-9_]+)", lib_rs))
        exported_classes = set(re.findall(r"add_class::<([a-zA-Z0-9_]+)>", lib_rs))
        exported_all = exported_funcs | exported_classes

        py_files = [
            REPO_ROOT / "nookfm" / "core" / "rust_bridge.py",
            REPO_ROOT / "nookfm" / "core" / "config.py",
            REPO_ROOT / "nookfm" / "filesystem" / "browser.py",
            REPO_ROOT / "nookfm" / "filesystem" / "mime.py",
            REPO_ROOT / "nookfm" / "filesystem" / "operations.py",
            REPO_ROOT / "nookfm" / "filesystem" / "batch.py",
            REPO_ROOT / "nookfm" / "filesystem" / "archives.py",
            REPO_ROOT / "nookfm" / "filesystem" / "trash.py",
            REPO_ROOT / "nookfm" / "search" / "engine.py",
            REPO_ROOT / "nookfm" / "previews" / "images.py",
            REPO_ROOT / "nookfm" / "previews" / "text.py",
        ]
        called_symbols: set[str] = set()
        for pf in py_files:
            txt = pf.read_text(encoding="utf-8")
            for m in re.findall(r"\b(?:rs|mod)\.([a-zA-Z0-9_]+)\s*\(", txt):
                called_symbols.add(m)

        missing = called_symbols - exported_all
        self.assertFalse(missing, f"Python calls missing in Rust lib.rs exports: {sorted(missing)}")

    def test_rust_bridge_fallback_and_env_disable(self) -> None:
        with mock.patch.dict(os.environ, {"NOOKFM_DISABLE_RUST": "1"}):
            self.assertIsNone(rust_bridge.load_rust_core(force_reload=True))
            status = rust_bridge.rust_backend_status()
            self.assertFalse(status.active)
            self.assertIn("NOOKFM_DISABLE_RUST", status.fallback_reason)
        # Reset cache
        rust_bridge.load_rust_core(force_reload=True)

    def test_python_wrappers_accept_rust_bridge_objects_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = root / "hello.txt"
            sample.write_text("rust bridge test\n", encoding="utf-8")

            fake_rs = types.SimpleNamespace(
                backend_info=lambda: types.SimpleNamespace(
                    name="nookfm_rs",
                    version="2.0.0",
                    target_arch="x86_64",
                    features=["directory-scan"],
                ),
                CancelToken=lambda: object(),
                scan_directory=lambda directory, **kw: [
                    types.SimpleNamespace(
                        name="hello.txt",
                        path=str(sample),
                        is_dir=False,
                        is_symlink=False,
                        is_hidden=False,
                        size=17,
                        modified=100.0,
                        created=100.0,
                        mode=0o100644,
                        mime_type="text/plain",
                        category="text",
                        symlink_target="",
                        permissions_str="-rw-r--r--",
                        is_executable=False,
                    )
                ],
                stat_entry=lambda p, **kw: types.SimpleNamespace(
                    name="hello.txt",
                    path=str(sample),
                    is_dir=False,
                    is_symlink=False,
                    is_hidden=False,
                    size=17,
                    modified=100.0,
                    created=100.0,
                    mode=0o100644,
                    mime_type="text/plain",
                    category="text",
                    symlink_target="",
                    permissions_str="-rw-r--r--",
                    is_executable=False,
                ),
                calculate_folder_stats=lambda folder, **kw: (17, 1, 0),
                disk_usage=lambda p: (1000, 400, 600),
                detect_mime=lambda p, **kw: "text/plain",
                category_for_mime=lambda m, s="": "text",
                parse_desktop_files=lambda dirs: [],
                compute_hashes=lambda p, **kw: {"sha256": "abc123"},
                copy_item_native=lambda s, d, **kw: d,
                move_item_native=lambda s, d, **kw: d,
                delete_permanently_native=lambda targets: len(targets),
                apply_rename_rule_rs=lambda p, idx, **kw: "renamed.txt",
                plan_batch_rename_rs=lambda paths, **kw: [
                    types.SimpleNamespace(
                        source=str(sample),
                        destination=str(root / "renamed.txt"),
                        operation="rename",
                        status="ok",
                        note="Ready",
                    )
                ],
                plan_batch_transfer_rs=lambda paths, dest_dir, op, **kw: [
                    types.SimpleNamespace(
                        source=str(sample),
                        destination=str(Path(dest_dir) / "hello.txt"),
                        operation=op,
                        status="ok",
                        note="Ready",
                    )
                ],
                execute_batch_rename_rs=lambda paths, **kw: [(str(sample), str(root / "renamed.txt"))],
                list_archive_rs=lambda p, fmt: [types.SimpleNamespace(name="a.txt", size=5, is_dir=False)],
                create_archive_rs=lambda srcs, out, fmt: out,
                extract_archive_rs=lambda arch, dst, fmt, **kw: dst,
                trash_move_rs=lambda t, r: types.SimpleNamespace(
                    name="hello.txt",
                    trash_file=str(Path(r) / "files" / "hello.txt"),
                    info_file=str(Path(r) / "info" / "hello.txt.trashinfo"),
                    original_path=t,
                    deletion_date="2026-01-01T00:00:00",
                    is_dir=False,
                    size=17,
                ),
                trash_list_rs=lambda r: [],
                native_filename_search=lambda root_dir, q, **kw: (
                    [
                        types.SimpleNamespace(
                            path=str(sample),
                            match_type="filename",
                            line_number=0,
                            snippet="",
                            size=17,
                            modified=100.0,
                            is_dir=False,
                        )
                    ],
                    False,
                ),
                native_content_search=lambda root_dir, q, **kw: ([], False),
                inspect_image_header=lambda p: {"width": "640", "height": "480", "format": "PNG"},
                read_text_preview_rs=lambda p, **kw: ("rust bridge test\n", False, False),
                atomic_write_text=lambda path, text: Path(path).write_text(text, encoding="utf-8"),
            )

            import sys

            with mock.patch.dict(sys.modules, {"nookfm._nookfm_rs": fake_rs}):
                rust_bridge.load_rust_core(force_reload=True)
                try:
                    mime = MimeService()
                    self.assertEqual(mime.detect_mime(sample), "text/plain")
                    self.assertEqual(mime.category_for_mime("text/plain", ".txt"), "text")
                    self.assertEqual(mime.list_applications(refresh=True), [])

                    browser = DirectoryBrowser(mime)
                    entries = browser.list_directory(root)
                    self.assertEqual(len(entries), 1)
                    self.assertEqual(entries[0].name, "hello.txt")
                    self.assertEqual(browser.stat_entry(sample).name, "hello.txt")
                    self.assertEqual(browser.calculate_folder_stats(root), (17, 1, 0))
                    self.assertEqual(browser.disk_usage(root), (1000, 400, 600))

                    trash = TrashService(trash_root=root / "trash")
                    ops = FileOperationsService(trash)
                    self.assertEqual(ops.compute_hashes(sample), {"sha256": "abc123"})
                    self.assertEqual(ops.copy_items([sample], root / "copy"), [root / "copy" / "hello.txt"])
                    self.assertEqual(ops.move_items([sample], root / "moved"), [root / "moved" / "hello.txt"])
                    self.assertEqual(ops.delete_permanently([sample]), 1)
                    self.assertEqual(trash.move_to_trash(sample).name, "hello.txt")
                    self.assertEqual(trash.list_items(), [])

                    rule = RenameRule(prefix="x_")
                    self.assertEqual(apply_rename_rule(sample, 1, rule), "renamed.txt")
                    self.assertEqual(len(plan_batch_rename([sample], rule)), 1)
                    self.assertEqual(len(plan_batch_transfer([sample], root / "dest", "copy")), 1)
                    self.assertEqual(execute_batch_rename([sample], rule), [(sample, root / "renamed.txt")])

                    arch = root / "bundle.zip"
                    self.assertEqual(create_archive([sample], arch, "zip"), arch)
                    self.assertEqual(len(list_archive(arch)), 1)
                    self.assertEqual(extract_archive(arch, root / "out"), root / "out")

                    self.assertEqual(inspect_image(sample)["width"], 640)
                    self.assertEqual(read_text_preview(sample), ("rust bridge test\n", False, False))

                    paths = AppPaths.resolve(base_override=root / "xdg")
                    bus = EventBus()
                    cfg = ConfigManager(paths, bus)
                    cfg.set("appearance.theme", "Midnight")
                    self.assertTrue(paths.config_file.is_file())

                    engine = SSearchEngine(paths, cfg)
                    with mock.patch.object(engine, "fd_binary", return_value=None):
                        rep = engine.execute(SearchQuery(root_dir=root, text="hello", mode=SearchMode.FILENAME))
                        self.assertEqual(rep.backend_used, "rust-walk")
                        self.assertEqual(len(rep.hits), 1)
                finally:
                    rust_bridge.load_rust_core(force_reload=True)

    def test_changelog_and_plugin_markdown_completeness(self) -> None:
        doc = (REPO_ROOT / "CHANGELOG_AND_PLUGINS.md").read_text(encoding="utf-8")
        for expected in (
            "v0.1.0",
            "v0.4.0",
            "v0.5.0",
            "v1.0.0",
            "v1.1.0",
            "v1.2.0",
            "v2.0.0",
            "BatchActionsDialog",
            "Overview",
            "Activity",
            "History",
            "ffmpeg",
            "Zen Browser",
            "QWaylandTextInputv3",
            "plugin.json",
            "PluginContext",
            "register_context_action",
            "register_preview_handler",
            "register_conversion_engine",
            "register_metadata_provider",
            "register_search_provider",
            "examples/plugins/word_count_plugin/",
            "rust/nookfm_rs/",
            "./scripts/build_rust.sh",
        ):
            self.assertIn(expected, doc)


if __name__ == "__main__":
    unittest.main()
