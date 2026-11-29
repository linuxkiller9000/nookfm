"""Search with odd text: leading dashes, regex characters, invalid regex, and noisy unreadable folders."""

import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.search.engine import SSearchEngine
from nookfm.search.filters import SearchMode, SearchQuery


class _Cfg:
    def get(self, key, default=None):
        return default

    def set(self, *a, **k):
        pass


class _Paths:
    def __init__(self, root: Path) -> None:
        self.search_history_file = root / "h.json"
        self.saved_searches_file = root / "s.json"
        self.config_dir = root
        self.state_dir = root


def engine(root: Path) -> SSearchEngine:
    try:
        return SSearchEngine(_Paths(root), _Cfg())
    except Exception:
        raise unittest.SkipTest("search engine needs the full application paths")


class TestSearchEdges(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.d = self.root / "d"
        self.d.mkdir()
        for n in ("-dash.txt", "a(b).txt", "plain.txt"):
            (self.d / n).write_text("needle (x) -dash\n")
        from nookfm.core.application import NookCoreApp

        self.core = NookCoreApp(base_dir_override=self.root / "state", load_plugins=False)
        self.eng = self.core.search

    def names(self, **kw):
        r = self.eng.execute(SearchQuery(root_dir=self.d, **kw))
        return sorted(h.path.name for h in r.hits), r

    def test_leading_dash_is_a_pattern(self) -> None:
        names, _ = self.names(text="-dash")
        self.assertEqual(names, ["-dash.txt"])
        names, _ = self.names(text="-dash", use_regex=True)
        self.assertEqual(names, ["-dash.txt"])

    def test_invalid_regex_searches_as_text_and_warns(self) -> None:
        names, r = self.names(text="a(b", use_regex=True)
        self.assertEqual(names, ["a(b).txt"])
        self.assertTrue(any("regular expression" in w for w in r.warnings))

    def test_content_search_with_leading_dash_and_parens(self) -> None:
        names, _ = self.names(text="-dash", mode=SearchMode.CONTENT)
        self.assertEqual(len(names), 3)
        names, _ = self.names(text="(x)", mode=SearchMode.CONTENT, exact_match=True)
        self.assertEqual(len(names), 3)

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_many_unreadable_folders_do_not_freeze_search(self) -> None:
        noisy = self.root / "noisy"
        noisy.mkdir()
        for i in range(2500):
            p = noisy / ("x" * 60 + str(i))
            p.mkdir()
            os.chmod(p, 0)
        try:
            result: list = []
            t = threading.Thread(target=lambda: result.append(self.eng.execute(SearchQuery(text="plain", root_dir=self.root, include_hidden=True))), daemon=True)
            t.start()
            t.join(20)
            self.assertFalse(t.is_alive(), "search hung while fd was writing errors")
        finally:
            for p in noisy.iterdir():
                os.chmod(p, 0o755)
            shutil.rmtree(noisy, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
