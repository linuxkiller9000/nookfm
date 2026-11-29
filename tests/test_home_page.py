"""Home page: pinned + recent folders, opt-in."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.filesystem import home


class TestHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = Path(tempfile.mkdtemp())
        cls.core = NookCoreApp(base_dir_override=cls.tmp / "s", load_plugins=False)

    def test_off_records_nothing(self) -> None:
        self.core.config.set("design.home_page", False)
        self.core.config.set("design.home_recent", [])
        home.record_visit(self.core.config, self.tmp)
        self.assertEqual(self.core.config.get("design.home_recent"), [])

    def test_recent_order_dedupe_cap_and_pinned_first(self) -> None:
        cfg = self.core.config
        cfg.set("design.home_page", True)
        cfg.set("design.home_recent", [])
        cfg.set("design.home_recent_limit", 3)
        dirs = []
        for n in "abcd":
            d = self.tmp / n
            d.mkdir(exist_ok=True)
            dirs.append(d)
        for d in dirs:
            home.record_visit(cfg, d)
        home.record_visit(cfg, dirs[2])
        self.assertEqual(cfg.get("design.home_recent"), [str(dirs[2]), str(dirs[3]), str(dirs[1])])
        paths = home.home_paths(cfg, [str(dirs[3]), str(self.tmp / "gone")])
        self.assertEqual(paths[0], ("Pinned", dirs[3]))
        self.assertEqual([p for s, p in paths if s == "Recent"], [dirs[2], dirs[1]])

    def test_clear(self) -> None:
        self.core.config.set("design.home_recent", ["/x"])
        home.clear_recent(self.core.config)
        self.assertEqual(self.core.config.get("design.home_recent"), [])


if __name__ == "__main__":
    unittest.main()
