"""Extensible search provider interface for s-search and plugins."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from nookfm.search.filters import SearchQuery


@dataclass
class SearchHit:
    path: Path
    match_type: str = "filename"  # "filename", "content", "plugin"
    line_number: int = 0
    snippet: str = ""
    size: int = 0
    modified: float = 0.0
    is_dir: bool = False


class SearchProvider(Protocol):
    provider_id: str
    display_name: str

    def search(
        self,
        query: SearchQuery,
        is_cancelled: Callable[[], bool],
    ) -> list[SearchHit]:
        ...
