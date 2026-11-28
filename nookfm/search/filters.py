"""Search query and filter definitions for s-search."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class SearchMode(str, Enum):
    FILENAME = "filename"
    CONTENT = "content"
    BOTH = "both"


@dataclass
class SearchQuery:
    text: str
    root_dir: Path
    mode: SearchMode = SearchMode.FILENAME
    extensions: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    include_hidden: bool = False
    case_sensitive: bool = False
    use_regex: bool = False
    exact_match: bool = False
    min_size_bytes: Optional[int] = None
    max_size_bytes: Optional[int] = None
    modified_within_days: Optional[int] = None
    max_results: int = 400
    saved_name: str = ""
