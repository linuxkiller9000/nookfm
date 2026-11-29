"""Painting a list must never run gio on the UI thread, and odd gio output must not crash."""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from nookfm.filesystem import custom_icons as ci


class TestNonBlocking(unittest.TestCase):
    def setUp(self) -> None:
        ci._gio_cache.clear()
        ci._gio_queued.clear()

    def test_nonblocking_never_calls_gio_inline_and_fills_cache(self) -> None:
        d = Path(tempfile.mkdtemp())
        icon = d / "i.png"
        icon.write_bytes(b"x")
        target = d / "f.txt"
        target.write_text("x")
        calls = []

        def slow(path):
            calls.append(path)
            time.sleep(0.05)
            return icon.as_uri()

        with mock.patch.object(ci, "read_gio_icon", slow), mock.patch.object(ci, "_gio", lambda: "/usr/bin/gio"):
            t0 = time.time()
            self.assertIsNone(ci.get_custom_icon(target, None, blocking=False))
            self.assertLess(time.time() - t0, 0.04)
            end = time.time() + 3
            got = None
            while time.time() < end and got is None:
                got = ci.get_custom_icon(target, None, blocking=False)
                time.sleep(0.02)
            self.assertEqual(got, icon)
            ci.get_custom_icon(target, None, blocking=False)
            self.assertEqual(len(calls), 1)

    def test_undecodable_output_does_not_raise(self) -> None:
        proc = ci._run([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'ab\\xffcd')"])
        self.assertIsNotNone(proc)
        self.assertIn("ab", proc.stdout)


if __name__ == "__main__":
    unittest.main()
