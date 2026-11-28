"""Stability, thread-safety, Wayland focus, and Qt lifecycle regression tests."""

from __future__ import annotations

import ast
import tempfile
import threading
import unittest
from pathlib import Path

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths
from nookfm.previews.thumbnails import ThumbnailCache
from nookfm.tasks.history import TaskHistoryStore
from nookfm.tasks.manager import TaskManager
from nookfm.ui.qt_safety import clear_focus_safely, is_qt_valid, mark_alive, mark_destroyed, safe_emit

REPO_ROOT = Path(__file__).resolve().parent.parent


class _DummySignal:
    def __init__(self, raise_runtime: bool = False) -> None:
        self.calls: list[tuple] = []
        self._raise = raise_runtime

    def emit(self, *args) -> None:
        if self._raise:
            raise RuntimeError("Internal C++ object already deleted.")
        self.calls.append(args)


class _DummyQObj:
    def __init__(self) -> None:
        self.destroyed = _DummySignal()


def _make_isolated_paths(root: Path) -> AppPaths:
    paths = AppPaths.resolve(root)
    paths.ensure_dirs()
    return paths


class TestQtSafetyHelpers(unittest.TestCase):
    def test_mark_alive_destroyed_and_safe_emit(self) -> None:
        self.assertFalse(is_qt_valid(None))
        obj = _DummyQObj()
        mark_alive(obj)
        self.assertTrue(is_qt_valid(obj))

        sig = _DummySignal()
        self.assertTrue(safe_emit(obj, sig, "hello", 42))
        self.assertEqual(sig.calls, [("hello", 42)])

        # Swallows C++ RuntimeError if Qt wrapper already died
        dead_sig = _DummySignal(raise_runtime=True)
        self.assertFalse(safe_emit(obj, dead_sig, 1))

        # After mark_destroyed, safe_emit does not emit at all
        mark_destroyed(obj)
        self.assertFalse(is_qt_valid(obj))
        self.assertFalse(safe_emit(obj, sig, "ignored"))
        self.assertEqual(len(sig.calls), 1)

        # clear_focus_safely tolerates destroyed/None objects cleanly
        clear_focus_safely(None)
        clear_focus_safely(obj)


class TestTaskManagerAndEventBusLifecycle(unittest.TestCase):
    def test_task_manager_shutdown_suppresses_post_shutdown_callbacks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = _make_isolated_paths(Path(tmp))
            bus = EventBus()
            cfg = ConfigManager(paths, bus)
            hist = TaskHistoryStore(paths.history_db)
            mgr = TaskManager(cfg, bus, hist)

            started = threading.Event()
            release = threading.Event()
            done_calls: list[str] = []

            def _slow(_ctx):
                started.set()
                release.wait(timeout=2.0)
                return "ok"

            mgr.submit(
                operation="Test",
                title="Slow job",
                fn=_slow,
                on_done=lambda rec, _res: done_calls.append(rec.task_id),
            )
            self.assertTrue(started.wait(timeout=1.0))
            mgr.shutdown()
            release.set()

            post_rec = mgr.submit(
                operation="Post",
                title="Ignored",
                fn=lambda _ctx: "nope",
                on_done=lambda rec, _res: done_calls.append(rec.task_id),
            )
            self.assertEqual(post_rec.status.value, "cancelled")
            self.assertEqual(done_calls, [])

    def test_event_bus_concurrent_subscribe_emit_unsubscribe(self) -> None:
        bus = EventBus()
        received: list[int] = []
        unsubs = [bus.subscribe("ping", lambda _ev, payload: received.append(payload)) for _ in range(8)]

        def _emitter() -> None:
            for i in range(40):
                bus.emit("ping", i)

        t = threading.Thread(target=_emitter)
        t.start()
        for unsub in unsubs[:4]:
            unsub()
        t.join(timeout=2.0)

        for unsub in unsubs[4:]:
            unsub()
        before = len(received)
        bus.emit("ping", 999)
        self.assertEqual(len(received), before)


class TestThumbnailCacheThreadSafety(unittest.TestCase):
    def test_concurrent_lru_reads_and_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _make_isolated_paths(root)
            bus = EventBus()
            cfg = ConfigManager(paths, bus)
            cache = ThumbnailCache(paths, cfg)

            fake_thumbs: list[tuple[Path, str, Path]] = []
            for i in range(300):
                src = root / f"src_{i}.png"
                src.write_bytes(b"img")
                key = cache.cache_key(src, 128)
                dst = paths.thumbnails_dir / f"{key}.png"
                dst.write_bytes(b"thumb")
                fake_thumbs.append((src, key, dst))

            errors: list[BaseException] = []

            def _worker(offset: int) -> None:
                try:
                    for round_idx in range(40):
                        src, key, dst = fake_thumbs[(round_idx * 7 + offset) % len(fake_thumbs)]
                        cache._remember(key, dst)
                        cache.get_cached(src, 128)
                except BaseException as exc:  # pragma: no cover - regression check
                    errors.append(exc)

            threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5.0)
            self.assertEqual(errors, [])


class TestUiLifecycleStaticGuards(unittest.TestCase):
    def test_batch_actions_async_on_done_does_not_emit_dialog_signal(self) -> None:
        src = (REPO_ROOT / "nookfm" / "ui" / "dialogs" / "batch_actions.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "submit":
                for kw in node.keywords:
                    if kw.arg == "on_done":
                        snippet = ast.get_source_segment(src, kw.value) or ""
                        self.assertNotIn("batch_completed.emit", snippet)
        self.assertIn("def done(self, result: int)", src)
        self.assertIn("clear_focus_safely(self)", src)

    def test_all_ui_event_subscribers_store_unsubs_and_define_cleanup(self) -> None:
        ui_files = sorted((REPO_ROOT / "nookfm" / "ui").rglob("*.py"))
        for path in ui_files:
            src = path.read_text(encoding="utf-8")
            if "events.subscribe(" in src:
                self.assertTrue(
                    "def cleanup(" in src or "def cleanup_before_quit(" in src,
                    f"{path.name} subscribes to events without cleanup()",
                )
                self.assertTrue(
                    "_unsubs" in src or "_event_unsubs" in src,
                    f"{path.name} must retain unsubscribe handles",
                )

    def test_wayland_focus_deferred_on_modal_inputs(self) -> None:
        for rel in ("nookfm/ui/shortcuts.py", "nookfm/ui/dialogs/zoxide_dialog.py"):
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("def showEvent(", src, f"{rel} should defer initial focus until showEvent")
            self.assertIn("def done(", src, f"{rel} should clear focus on done()")
            self.assertIn("clear_focus_safely(self)", src, f"{rel} should call clear_focus_safely(self)")

    def test_file_view_uses_persistent_index_and_path_for_hover(self) -> None:
        src = (REPO_ROOT / "nookfm" / "ui" / "file_view.py").read_text(encoding="utf-8")
        self.assertIn("QPersistentModelIndex", src)
        self.assertNotIn("QModelIndex(target)", src)
        self.assertIn("self.model.index(target.row(), 0)", src)
        self.assertIn("QEvent.Type.HoverMove", src)
        self.assertIn("_on_column_item_entered", src)
        self.assertIn("_hover_epoch", src)
        self.assertIn("_reset_hover_state", src)


if __name__ == "__main__":
    unittest.main()
