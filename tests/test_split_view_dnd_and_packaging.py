"""Tests for Split View, Spring-Loaded drag hover, empty-folder context menus, bug fixes & AUR packaging."""

from __future__ import annotations

import ast
import os
import tempfile
import unittest
from pathlib import Path

from nookfm import __version__
from nookfm.core.application import NookCoreApp
from nookfm.core.config import DEFAULT_SHORTCUTS, default_config
from nookfm.ui.dnd import can_spring_hover_directory
from nookfm.ui.layouts import (
    DEFAULT_SPRING_HOVER_DELAY_MS,
    DEFAULT_TOPBAR_ELEMENTS,
    MAX_SPRING_HOVER_DELAY_MS,
    MIN_SPRING_HOVER_DELAY_MS,
    TOPBAR_ELEMENT_LABELS,
    clamp_spring_hover_delay,
    normalize_split_orientation,
)
from nookfm.ui.shortcuts import SHORTCUT_CATALOG

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSplitViewAndSpringHoverHelpers(unittest.TestCase):
    def test_split_orientation_and_delay_clamping(self) -> None:
        self.assertEqual(normalize_split_orientation("horizontal"), "horizontal")
        self.assertEqual(normalize_split_orientation("VERTICAL"), "vertical")
        self.assertEqual(normalize_split_orientation("unknown"), "horizontal")
        self.assertEqual(normalize_split_orientation(None), "horizontal")

        self.assertEqual(clamp_spring_hover_delay(None), DEFAULT_SPRING_HOVER_DELAY_MS)
        self.assertEqual(clamp_spring_hover_delay("bad"), DEFAULT_SPRING_HOVER_DELAY_MS)
        self.assertEqual(clamp_spring_hover_delay(50), MIN_SPRING_HOVER_DELAY_MS)
        self.assertEqual(clamp_spring_hover_delay(9999), MAX_SPRING_HOVER_DELAY_MS)
        self.assertEqual(clamp_spring_hover_delay(700), 700)

    def test_can_spring_hover_directory_blocks_self_and_descendants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder_a = root / "folder_a"
            sub_a = folder_a / "sub"
            folder_b = root / "folder_b"
            file_a = folder_a / "notes.txt"
            sub_a.mkdir(parents=True)
            folder_b.mkdir()
            file_a.write_text("hi", encoding="utf-8")

            # Hovering dragged folder over itself or its own subfolder is blocked
            self.assertFalse(can_spring_hover_directory([folder_a], folder_a))
            self.assertFalse(can_spring_hover_directory([folder_a], sub_a))
            # Hovering over a sibling directory or parent directory is allowed
            self.assertTrue(can_spring_hover_directory([folder_a], folder_b))
            self.assertTrue(can_spring_hover_directory([file_a], folder_b))
            # Hovering a dragged folder back onto its parent (e.g., breadcrumb) is allowed
            self.assertTrue(can_spring_hover_directory([sub_a], folder_a))
            # Hovering empty sources or non-directory targets is blocked
            self.assertFalse(can_spring_hover_directory([], folder_b))
            self.assertFalse(can_spring_hover_directory([file_a], file_a))

    def test_config_defaults_shortcuts_and_topbar_elements(self) -> None:
        cfg = default_config()
        self.assertTrue(cfg["general"]["restore_split_state"])
        self.assertEqual(cfg["appearance"]["split_orientation"], "horizontal")
        self.assertTrue(cfg["files"]["spring_loaded_enabled"])
        self.assertEqual(cfg["files"]["spring_loaded_delay_ms"], DEFAULT_SPRING_HOVER_DELAY_MS)

        for key in ("toggle_split", "toggle_split_alt", "switch_pane", "swap_panes"):
            self.assertIn(key, DEFAULT_SHORTCUTS)
        self.assertIn("split_view", DEFAULT_TOPBAR_ELEMENTS)
        self.assertIn("split_view", {k for k, _ in TOPBAR_ELEMENT_LABELS})
        self.assertIn(("toggle_split", "F3"), [(s.action_id, s.default_sequence) for s in SHORTCUT_CATALOG])
        self.assertIn(("switch_pane", "F6"), [(s.action_id, s.default_sequence) for s in SHORTCUT_CATALOG])

    def test_session_split_state_roundtrip_and_backwards_compat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dir_a = root / "dir_a"
            dir_b = root / "dir_b"
            dir_a.mkdir()
            dir_b.mkdir()

            app = NookCoreApp(base_dir_override=root / "xdg", load_plugins=False)
            try:
                app.save_session(
                    [dir_a],
                    0,
                    split_enabled=True,
                    split_orientation="vertical",
                    secondary_path=dir_b,
                    active_pane="secondary",
                )
                tabs, idx = app.load_session()
                self.assertEqual(tabs, [dir_a])
                self.assertEqual(idx, 0)

                sp_en, sp_or, sec_path, act_pane = app.load_split_state()
                self.assertTrue(sp_en)
                self.assertEqual(sp_or, "vertical")
                self.assertEqual(sec_path, dir_b)
                self.assertEqual(act_pane, "secondary")
            finally:
                app.shutdown()


class TestUiFixesAndSplitArchitectureStatic(unittest.TestCase):
    def test_empty_folder_and_special_view_context_menus_wired(self) -> None:
        fv_src = (REPO_ROOT / "nookfm" / "ui" / "file_view.py").read_text(encoding="utf-8")
        cm_src = (REPO_ROOT / "nookfm" / "ui" / "context_menus.py").read_text(encoding="utf-8")

        for expected in (
            "_empty_state.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)",
            "_gallery_page.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)",
            "_column_scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)",
            "_on_column_context",
            "_on_tree_context",
            "def active_context_dir(self)",
            "def special_mode(self)",
        ):
            self.assertIn(expected, fv_src)

        self.assertIn("def _build_special_empty_menu(", cm_src)
        self.assertIn("Empty Trash", cm_src)
        self.assertIn("Open in Other Pane", cm_src)
        self.assertIn("Copy to Other Pane", cm_src)
        self.assertIn("Move to Other Pane", cm_src)
        self.assertIn("Open Split View", cm_src)
        self.assertIn("Close Split View", cm_src)
        # Disambiguated multi-select Batch labels
        self.assertIn("Batch Rename...", cm_src)
        self.assertIn("Batch Move / Copy / Chmod...", cm_src)

    def test_bug_fixes_across_file_view_tabs_toolbar_sidebar_mediaplayer(self) -> None:
        fv_src = (REPO_ROOT / "nookfm" / "ui" / "file_view.py").read_text(encoding="utf-8")
        # Thumbnail queue should not permanently blacklist overflow > 24
        self.assertIn("OrderedDict", fv_src)
        self.assertIn("_drain_thumb_queue", fv_src)
        self.assertNotIn("len(self._thumbs_inflight) < 24:\n            self._thumbs_inflight.add", fv_src)

        tabs_src = (REPO_ROOT / "nookfm" / "ui" / "tabs.py").read_text(encoding="utf-8")
        self.assertNotIn("_pinned_indices", tabs_src)
        self.assertIn("is_tab_pinned", tabs_src)
        self.assertIn("set_tab_pinned", tabs_src)
        self.assertIn("create_spring_hover_controller_qt", tabs_src)

        tb_src = (REPO_ROOT / "nookfm" / "ui" / "toolbar.py").read_text(encoding="utf-8")
        self.assertIn("split_view_toggled", tb_src)
        self.assertIn("set_split_active", tb_src)
        self.assertIn("create_spring_hover_controller_qt", tb_src)

        sb_src = (REPO_ROOT / "nookfm" / "ui" / "navigation_sidebar.py").read_text(encoding="utf-8")
        self.assertIn("row_widget = QWidget()", sb_src)
        self.assertIn("create_spring_hover_controller_qt", sb_src)

        mp_src = (REPO_ROOT / "nookfm" / "ui" / "media_player.py").read_text(encoding="utf-8")
        tree = ast.parse(mp_src)
        top_imports = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        self.assertIn("QSize", top_imports)
        self.assertIn("QIcon", top_imports)
        self.assertNotIn("setIconSize(btn.sizeHint())", mp_src)

        mw_src = (REPO_ROOT / "nookfm" / "ui" / "main_window.py").read_text(encoding="utf-8")
        self.assertIn("SplitPaneWidget", mw_src)
        self.assertIn("self._sync_primary_tab_label(sess)", mw_src)


class TestAurPackagingAndRepoOrganization(unittest.TestCase):
    def test_build_sh_packaging_xdg_and_docs_exist(self) -> None:
        build_sh = REPO_ROOT / "build.sh"
        pkgbuild = REPO_ROOT / "packaging" / "arch" / "PKGBUILD"
        srcinfo = REPO_ROOT / "packaging" / "arch" / ".SRCINFO"
        desktop = REPO_ROOT / "packaging" / "xdg" / "nookfm.desktop"
        svg = REPO_ROOT / "packaging" / "xdg" / "nookfm.svg"

        for p in (build_sh, pkgbuild, srcinfo, desktop, svg):
            self.assertTrue(p.is_file(), f"Missing organized artifact: {p}")

        self.assertTrue(os.access(build_sh, os.X_OK), "build.sh should be executable")

        b_txt = build_sh.read_text(encoding="utf-8")
        self.assertIn("paru -Bi", b_txt)
        self.assertIn("packaging/arch", b_txt)
        self.assertIn("--pkg-only", b_txt)
        self.assertIn("--check", b_txt)

        pkg_txt = pkgbuild.read_text(encoding="utf-8")
        self.assertIn(f"pkgver={__version__}", pkg_txt)
        self.assertIn("packaging/xdg/nookfm.desktop", pkg_txt)
        self.assertIn("packaging/xdg/nookfm.svg", pkg_txt)
        self.assertIn("PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1", pkg_txt)

        cargo_txt = (REPO_ROOT / "rust" / "nookfm_rs" / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn("abi3-py310", cargo_txt)

        for cfg_path in (
            REPO_ROOT / ".cargo" / "config.toml",
            REPO_ROOT / "rust" / "nookfm_rs" / ".cargo" / "config.toml",
        ):
            self.assertTrue(cfg_path.is_file(), f"Missing Cargo config: {cfg_path}")
            self.assertIn('PYO3_USE_ABI3_FORWARD_COMPATIBILITY = "1"', cfg_path.read_text(encoding="utf-8"))

        pyproject_txt = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('bindings = "pyo3"', pyproject_txt)

        appimage_builder = REPO_ROOT / "packaging" / "appimage" / "build_appimage.sh"
        self.assertTrue(appimage_builder.is_file())
        self.assertTrue(os.access(appimage_builder, os.X_OK), "build_appimage.sh should be executable")
        ab_txt = appimage_builder.read_text(encoding="utf-8")
        self.assertIn("PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1", ab_txt)
        self.assertIn("NOOKFM_APPIMAGE=1", ab_txt)
        self.assertIn("AppRun", ab_txt)

        self.assertIn("--appimage", b_txt)
        self.assertIn("--update", b_txt)
        self.assertIn("PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1", b_txt)
        self.assertIn("options=('!debug')", pkg_txt)

        insp_txt = (REPO_ROOT / "nookfm" / "ui" / "inspector.py").read_text(encoding="utf-8")
        self.assertIn("ScrollBarAlwaysOff", insp_txt)
        self.assertIn("_wrap_title_text", insp_txt)
        self.assertIn("QSizePolicy.Policy.Ignored", insp_txt)
        self.assertIn('getattr(self, "_meta_card", None)', insp_txt)

        from nookfm.core.paths import AppPaths
        with tempfile.TemporaryDirectory() as ptmp:
            prev = os.environ.get("NOOKFM_PORTABLE_DIR")
            os.environ["NOOKFM_PORTABLE_DIR"] = ptmp
            try:
                resolved = AppPaths.resolve()
                self.assertEqual(resolved.config_dir, Path(ptmp) / "config")
                self.assertEqual(resolved.data_dir, Path(ptmp) / "data")
            finally:
                if prev is None:
                    os.environ.pop("NOOKFM_PORTABLE_DIR", None)
                else:
                    os.environ["NOOKFM_PORTABLE_DIR"] = prev

        src_txt = srcinfo.read_text(encoding="utf-8")
        self.assertIn(f"pkgver = {__version__}", src_txt)

        doc = (REPO_ROOT / "CHANGELOG_AND_PLUGINS.md").read_text(encoding="utf-8")
        for expected in ("v2.1.0", "Spring-Loaded", "Split View", "./build.sh", "paru -Bi", "AppImage"):
            self.assertIn(expected, doc)


if __name__ == "__main__":
    unittest.main()
