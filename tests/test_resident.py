"""Background (resident) mode: IPC roundtrips, fast-path miss, and the setting."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox

from nookfm.core.application import NookCoreApp
from nookfm.core.resident import ResidentServer, send_to_resident


def _pump_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class TestResidentIPC(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _server(self, tag: str) -> ResidentServer:
        server = ResidentServer(name=f"nookfm-test-{tag}-{os.getpid()}")
        self.assertTrue(server.listen())
        self.addCleanup(server.close)
        return server

    def test_open_roundtrip(self) -> None:
        server = self._server("open")
        got: list[str] = []
        server.open_requested.connect(got.append)
        self.assertTrue(send_to_resident("open\n/home/user/Documents", name=server.name))
        self.assertTrue(_pump_until(lambda: bool(got)))
        self.assertEqual(got, ["/home/user/Documents"])

    def test_open_without_path(self) -> None:
        server = self._server("openempty")
        got: list[str] = []
        server.open_requested.connect(got.append)
        self.assertTrue(send_to_resident("open\n", name=server.name))
        self.assertTrue(_pump_until(lambda: bool(got)))
        self.assertEqual(got, [""])

    def test_quit_roundtrip(self) -> None:
        server = self._server("quit")
        got: list[bool] = []
        server.quit_requested.connect(lambda: got.append(True))
        self.assertTrue(send_to_resident("quit", name=server.name))
        self.assertTrue(_pump_until(lambda: bool(got)))

    def test_unknown_command_is_ignored(self) -> None:
        server = self._server("bogus")
        fired: list[str] = []
        server.open_requested.connect(fired.append)
        server.quit_requested.connect(lambda: fired.append("quit"))
        self.assertTrue(send_to_resident("bogus-command", name=server.name))
        QApplication.processEvents()
        time.sleep(0.05)
        QApplication.processEvents()
        self.assertEqual(fired, [])

    def test_no_resident_returns_false_fast(self) -> None:
        start = time.monotonic()
        self.assertFalse(send_to_resident("open\n", name=f"nookfm-missing-{os.getpid()}", timeout_ms=100))
        self.assertLess(time.monotonic() - start, 1.0)


class TestBackgroundModeSetting(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nookfm-resident-"))
        self.core = NookCoreApp(base_dir_override=self.tmp, load_plugins=False)

    def test_default_is_off(self) -> None:
        self.assertFalse(bool(self.core.config.get("general.background_mode", False)))

    def test_general_page_has_the_toggle(self) -> None:
        from nookfm.settings.pages.core_pages import build_general_page

        page = build_general_page(self.core, None)
        boxes = page.findChildren(QCheckBox)
        box = next(b for b in boxes if "background" in b.text().lower())
        self.assertFalse(box.isChecked())
        box.setChecked(True)
        self.assertTrue(bool(self.core.config.get("general.background_mode", False)))
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
