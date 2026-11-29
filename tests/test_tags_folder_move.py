"""Tags follow files inside a folder that is renamed or moved."""

import unittest
from pathlib import Path

from nookfm.filesystem import tags


class Cfg:
    def __init__(self) -> None:
        self.d: dict = {}

    def get(self, key, default=None):
        return self.d.get(key, default)

    def set(self, key, value):
        self.d[key] = value


class TestFolderMove(unittest.TestCase):
    def test_children_are_rekeyed(self) -> None:
        cfg = Cfg()
        cfg.d[tags.CONFIG_KEY] = {
            "/x/old": ["work"],
            "/x/old/a.txt": ["red"],
            "/x/old/sub/b.txt": ["blue", "red"],
            "/x/older/c.txt": ["keep"],
        }
        tags.follow_move(Path("/x/old"), Path("/y/new"), cfg)
        data = cfg.d[tags.CONFIG_KEY]
        self.assertEqual(data["/y/new/a.txt"], ["red"])
        self.assertEqual(data["/y/new/sub/b.txt"], ["blue", "red"])
        self.assertEqual(data["/y/new"], ["work"])
        self.assertEqual(data["/x/older/c.txt"], ["keep"])
        self.assertNotIn("/x/old/a.txt", data)


if __name__ == "__main__":
    unittest.main()
