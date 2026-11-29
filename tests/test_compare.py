import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.filesystem.compare import compare_files


class TestCompare(unittest.TestCase):
    def setUp(self) -> None:
        self.d = Path(tempfile.mkdtemp(prefix="nookfm-cmp-"))

    def f(self, name: str, data: bytes) -> Path:
        p = self.d / name
        p.write_bytes(data)
        return p

    def test_identical(self) -> None:
        self.assertEqual(compare_files(self.f("a", b"x\n"), self.f("b", b"x\n")).kind, "identical")

    def test_text_diff_counts(self) -> None:
        r = compare_files(self.f("a", b"one\ntwo\nthree\n"), self.f("b", b"one\n2\nthree\nfour\n"))
        self.assertEqual((r.kind, r.added, r.removed), ("text", 2, 1))
        self.assertIn("-two", r.diff)
        self.assertIn("+four", r.diff)

    def test_binary_and_missing(self) -> None:
        self.assertEqual(compare_files(self.f("a", b"\x00\x01"), self.f("b", b"\x00\x02")).kind, "binary")
        self.assertEqual(compare_files(self.d / "nope", self.f("b", b"x")).kind, "error")

    def test_menu_entry_only_for_two_files_and_setting(self) -> None:
        from PySide6.QtWidgets import QApplication, QMenu

        from nookfm.core.application import NookCoreApp
        from nookfm.filesystem.browser import FileEntry
        from nookfm.ui.context_menus import ContextMenuBuilder

        QApplication.instance() or QApplication([])

        class H:
            def __getattr__(self, n):
                return lambda *a, **k: None

        core = NookCoreApp(base_dir_override=self.d / "s", load_plugins=False)

        def entry(n: str) -> FileEntry:
            p = self.f(n, b"x")
            return FileEntry(name=n, path=p, is_dir=False, is_symlink=False, is_hidden=False, size=1,
                             modified=0.0, created=0.0, mode=0o644, mime_type="text/plain", category="document")

        def top(entries) -> list[str]:
            m = QMenu()
            ContextMenuBuilder(core, H())._build_multi_menu(m, entries, self.d, all_folders=False, compact=True)
            return [a.text() for a in m.actions()]

        two = [entry("a1"), entry("a2")]
        self.assertIn("Compare Files", top(two))
        self.assertNotIn("Compare Files", top(two + [entry("a3")]))
        core.config.set("files.compare_files", False)
        self.assertNotIn("Compare Files", top(two))

    def test_dialog_builds(self) -> None:
        from PySide6.QtWidgets import QApplication

        from nookfm.ui.dialogs.compare import CompareDialog

        QApplication.instance() or QApplication([])
        dlg = CompareDialog(self.f("a", b"one\n"), self.f("b", b"two\n"))
        self.assertIn("1 lines added", dlg._summary.text())
        dlg.close()


if __name__ == "__main__":
    unittest.main()
