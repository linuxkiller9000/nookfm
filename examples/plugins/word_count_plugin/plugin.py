"""Example NookFM plugin demonstrating context menu actions and side-view metadata."""

from __future__ import annotations

from nookfm.filesystem.browser import FileEntry
from nookfm.plugins.api import ContextMenuAction, PluginContext


class _LineCountMetadataProvider:
    provider_id = "word-count-meta"

    def provide_metadata(self, entry: FileEntry) -> dict[str, str]:
        if entry.is_dir or entry.category != "text" or entry.size > 512 * 1024:
            return {}
        try:
            text = entry.path.read_text(encoding="utf-8", errors="replace")
            return {
                "Lines": str(len(text.splitlines())),
                "Words": str(len(text.split())),
            }
        except OSError:
            return {}


class WordCountPlugin:
    def __init__(self) -> None:
        self._ctx: PluginContext | None = None

    def activate(self, ctx: PluginContext) -> None:
        self._ctx = ctx
        ctx.register_metadata_provider(_LineCountMetadataProvider())
        ctx.register_context_action(
            ContextMenuAction(
                action_id="word_count.count",
                label="Count Words & Lines",
                targets="file",
                callback=self._on_count,
            )
        )

    def _on_count(self, entries: list[FileEntry], _current_dir) -> None:
        if not self._ctx or not entries:
            return
        entry = entries[0]
        try:
            text = entry.path.read_text(encoding="utf-8", errors="replace")
            self._ctx.notify(
                f"{entry.name}: {len(text.splitlines())} lines, {len(text.split())} words",
                level="info",
            )
        except OSError as exc:
            self._ctx.notify(f"Cannot read {entry.name}: {exc}", level="error")

    def deactivate(self) -> None:
        self._ctx = None
