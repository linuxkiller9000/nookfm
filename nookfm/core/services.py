"""Dependency-injection service container for NookFM."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from nookfm.core.config import ConfigManager
from nookfm.core.events import EventBus
from nookfm.core.paths import AppPaths


@dataclass
class ServiceRegistry:
    """Central registry of NookFM core services shared by UI, CLI, and plugins."""

    paths: AppPaths
    events: EventBus
    config: ConfigManager
    extras: dict[str, Any] = field(default_factory=dict)

    def register(self, name: str, service: Any) -> None:
        self.extras[name] = service

    def get(self, name: str, default: Any = None) -> Optional[Any]:
        return self.extras.get(name, default)
