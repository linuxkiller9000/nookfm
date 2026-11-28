"""s-search — Fast asynchronous search engine powered by fd and ripgrep with safe fallbacks."""

from __future__ import annotations

from nookfm.search.engine import SSearchEngine, SearchResult
from nookfm.search.filters import SearchMode, SearchQuery
from nookfm.search.providers import SearchProvider

__all__ = [
    "SSearchEngine",
    "SearchMode",
    "SearchProvider",
    "SearchQuery",
    "SearchResult",
]
