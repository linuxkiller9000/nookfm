"""Tests for s-search, navigation history, bookmarks, zoxide, and view-process SQLite history."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.filesystem.mime import MimeService
from nookfm.navigation.bookmarks import BookmarkService
from nookfm.navigation.history import NavigationHistory
from nookfm.navigation.zoxide import ZoxideService
from nookfm.search.engine import SSearchEngine
from nookfm.search.filters import SearchMode, SearchQuery
from nookfm.tasks.history import TaskHistoryStore
from nookfm.tasks.manager import TaskContext, TaskManager
from nookfm.tasks.models import TaskStatus


class TestSearchNavigationTasks(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nookfm_test_snt_")
        self.root = Path(self._tmp.name)
        self.paths = AppPaths.resolve(base_override=self.root / "app")
        self.paths.ensure_dirs()
        self.events = EventBus()
        self.config = ConfigManager(self.paths, self.events)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_navigation_history_and_bookmarks(self) -> None:
        a, b, c = self.root / "a", self.root / "b", self.root / "c"
        hist = NavigationHistory(a)
        hist.push(b)
        hist.push(c)
        self.assertTrue(hist.can_back())
        self.assertEqual(hist.back(), b)
        self.assertEqual(hist.back(), a)
        self.assertFalse(hist.can_back())
        self.assertEqual(hist.forward(), b)

        bm = BookmarkService(self.paths, self.events)
        bm.add(a, name="Alpha", kind="bookmark")
        bm.add(b, name="Beta", kind="bookmark")
        self.assertTrue(bm.toggle_favorite(c))
        self.assertTrue(bm.is_favorite(c))
        bm.reorder("bookmark", [str(b), str(a)])
        self.assertEqual([x.name for x in bm.list_by_kind("bookmark")], ["Beta", "Alpha"])

    def test_custom_command_shortcuts_persistence_and_execution(self) -> None:
        # Backward compatibility with legacy bookmark JSON missing command fields
        self.paths.bookmarks_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.bookmarks_file.write_text(
            json.dumps([{"name": "Legacy", "path": str(self.root), "kind": "custom"}]),
            encoding="utf-8",
        )
        bm = BookmarkService(self.paths, self.events)
        legacy = bm.list_by_kind("custom")[0]
        self.assertEqual(legacy.item_type, "path")
        self.assertEqual(legacy.command, "")

        # Add, update, persist, reload, and execute a custom command shortcut
        workdir = self.root / "work"
        workdir.mkdir()
        target_file = workdir / "hello world.txt"
        target_file.write_text("hi\n", encoding="utf-8")

        created = bm.add_command(
            name="Touch Flag",
            command="touch {dir}/ran_flag.txt",
            working_dir=str(workdir),
            run_in_terminal=False,
        )
        self.assertTrue(created.path.startswith("cmd:"))
        self.assertEqual(created.item_type, "command")

        bm.update_item(
            created.path,
            name="Touch Flag Updated",
            command="touch ran_flag.txt && printf %s {file} > arg.txt",
            kind="custom",
        )

        # Reload from disk in fresh service
        bm2 = BookmarkService(self.paths, self.events)
        custom_items = bm2.list_by_kind("custom")
        cmd_item = next(x for x in custom_items if x.path == created.path)
        self.assertEqual(cmd_item.name, "Touch Flag Updated")
        self.assertIn("{file}", cmd_item.command)

        expanded = MimeService.expand_command_placeholders(
            cmd_item.command,
            working_dir=workdir,
            selected_paths=[target_file],
        )
        self.assertIn("hello world.txt", expanded)

        mime = MimeService()
        ok = mime.run_custom_command(
            cmd_item.command,
            working_dir=workdir,
            selected_paths=[target_file],
            run_in_terminal=False,
        )
        self.assertTrue(ok)
        import time

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if (workdir / "ran_flag.txt").is_file() and (workdir / "arg.txt").is_file():
                break
            time.sleep(0.05)

        self.assertTrue((workdir / "ran_flag.txt").is_file())
        self.assertEqual((workdir / "arg.txt").read_text(encoding="utf-8"), str(target_file))

        self.assertTrue(bm2.remove(created.path, kind="custom"))
        self.assertIsNone(bm2.get_item(created.path, kind="custom"))

    def test_zoxide_graceful_behavior(self) -> None:
        zox = ZoxideService(self.config)
        # Regardless of whether zoxide is installed, calls must never crash
        entries = zox.list_entries("tmp")
        self.assertIsInstance(entries, list)

    def test_s_search_filename_and_content_and_saved(self) -> None:
        corpus = self.root / "corpus"
        corpus.mkdir()
        (corpus / "alpha_report.md").write_text("NookFM search needle line\n", encoding="utf-8")
        (corpus / "beta_notes.py").write_text("def hello():\n    return 'world'\n", encoding="utf-8")
        (corpus / ".hidden_file.md").write_text("needle hidden\n", encoding="utf-8")

        engine = SSearchEngine(self.paths, self.config)
        q1 = SearchQuery(text="alpha", root_dir=corpus, mode=SearchMode.FILENAME, extensions=["md"])
        r1 = engine.execute(q1)
        self.assertTrue(any(h.path.name == "alpha_report.md" for h in r1.hits))

        q2 = SearchQuery(text="needle", root_dir=corpus, mode=SearchMode.CONTENT, include_hidden=False)
        r2 = engine.execute(q2)
        self.assertEqual(len(r2.hits), 1)
        self.assertEqual(r2.hits[0].path.name, "alpha_report.md")

        engine.save_search("Markdown Needles", q2)
        saved = engine.list_saved_searches()
        self.assertEqual(saved[0]["name"], "Markdown Needles")
        self.assertIn("needle", engine.get_history())

    def test_view_process_active_vs_history_and_sqlite_persistence(self) -> None:
        store = TaskHistoryStore(self.paths.history_db)
        tm = TaskManager(self.config, self.events, store)

        started = threading.Event()
        release = threading.Event()

        def _blocking_work(ctx: TaskContext) -> str:
            started.set()
            ctx.set_progress(0.3, "Moving")
            release.wait(timeout=5.0)
            return "moved"

        def _fast_work(ctx: TaskContext) -> str:
            ctx.set_progress(0.5, "Halfway")
            return "ok"

        active_rec = tm.submit("Move", "Active Move", _blocking_work, source="/x", destination="/y", category="file")
        self.assertTrue(started.wait(timeout=3.0))

        # While running, it must appear in active_tasks() and NOT in history_tasks()
        self.assertTrue(any(t.task_id == active_rec.task_id for t in tm.active_tasks()))
        self.assertFalse(any(t.task_id == active_rec.task_id for t in tm.history_tasks()))

        release.set()
        done_rec = tm.submit("Copy", "Test Copy", _fast_work, source="/a", destination="/b", category="file", indeterminate=False)
        tm.wait_all(timeout=5.0)

        self.assertEqual(active_rec.status, TaskStatus.COMPLETED)
        self.assertEqual(done_rec.status, TaskStatus.COMPLETED)
        self.assertEqual(done_rec.progress, 1.0)

        # Once finished, active_tasks() is empty and history_tasks() contains both
        self.assertEqual(tm.active_tasks(), [])
        hist_ids = {t.task_id for t in tm.history_tasks()}
        self.assertIn(active_rec.task_id, hist_ids)
        self.assertIn(done_rec.task_id, hist_ids)
        tm.shutdown()

        # Re-open SQLite store to confirm persistence across restarts
        store2 = TaskHistoryStore(self.paths.history_db)
        recent = store2.list_recent()
        self.assertTrue(any(r.task_id == done_rec.task_id and r.status == TaskStatus.COMPLETED for r in recent))


if __name__ == "__main__":
    unittest.main()
