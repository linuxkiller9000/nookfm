"""Guards for two slow paths found by the 5k/20k-file stress test."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.filesystem import tags as tags_mod


class _Cfg:
    def __init__(self, data):
        self.data = data

    def get(self, key, default=None):
        return self.data.get(key, default)


class TestTagPaintPath(unittest.TestCase):
    def test_fast_lookup_never_spawns_a_process(self) -> None:
        cfg = _Cfg({tags_mod.CONFIG_KEY: {"/a/b.txt": ["starred", "work"], "/c": "x,y"}})
        with mock.patch.object(tags_mod.subprocess, "run", side_effect=AssertionError("spawned")):
            self.assertEqual(tags_mod.get_tags_fast(Path("/a/b.txt"), cfg), ["starred", "work"])
            self.assertEqual(tags_mod.get_tags_fast(Path("/c"), cfg), ["x", "y"])
            self.assertEqual(tags_mod.get_tags_fast(Path("/none"), cfg), [])

    def test_model_tags_column_does_not_spawn_gio(self) -> None:
        from PySide6.QtWidgets import QApplication

        from nookfm.core.application import NookCoreApp
        from nookfm.filesystem.browser import FileEntry
        from nookfm.ui.file_view import FileTableModel

        QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp())
        core = NookCoreApp(base_dir_override=tmp / "s", load_plugins=False)
        model = FileTableModel(core)
        entry = FileEntry(name="a", path=tmp / "a", is_dir=False, is_symlink=False, is_hidden=False,
                          size=1, modified=0.0, created=0.0, mode=0o644, mime_type="text/plain", category="document")
        with mock.patch.object(tags_mod.subprocess, "run", side_effect=AssertionError("spawned")):
            for _ in range(50):
                model.tags_for(entry)


if __name__ == "__main__":
    unittest.main()
