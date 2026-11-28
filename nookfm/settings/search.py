"""Pure-Python settings search index and query matcher for NookFM Settings Center."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SettingSearchRecord:
    category_idx: int
    category_title: str
    title: str
    keywords: str
    target_widget: Any = None


def filter_setting_records(
    records: list[SettingSearchRecord],
    query: str,
) -> list[SettingSearchRecord]:
    """Return matching setting records ordered by relevance (title match before keyword match)."""
    q = (query or "").strip().lower()
    if not q:
        return []
    tokens = [tok for tok in q.split() if tok]
    scored: list[tuple[int, int, SettingSearchRecord]] = []
    for idx, rec in enumerate(records):
        title_l = rec.title.lower()
        cat_l = rec.category_title.lower()
        hay = f"{cat_l} {title_l} {rec.keywords.lower()}"
        if all(tok in hay for tok in tokens):
            rank = 0 if q in title_l else (1 if all(t in title_l for t in tokens) else 2)
            scored.append((rank, idx, rec))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in scored]
