"""Navigation services: tab history, bookmarks, favorites, and zoxide integration."""

from __future__ import annotations

from nookfm.navigation.bookmarks import BookmarkItem, BookmarkService
from nookfm.navigation.history import NavigationHistory
from nookfm.navigation.zoxide import ZoxideEntry, ZoxideService

__all__ = [
    "BookmarkItem",
    "BookmarkService",
    "NavigationHistory",
    "ZoxideEntry",
    "ZoxideService",
]
