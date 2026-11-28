"""Lightweight thread-safe publish/subscribe event bus."""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)

EventCallback = Callable[[str, Any], None]


class EventBus:
    """In-process pub/sub event bus with error isolation per subscriber."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: dict[str, list[EventCallback]] = defaultdict(list)

    def subscribe(self, event_name: str, callback: EventCallback) -> Callable[[], None]:
        with self._lock:
            if callback not in self._subscribers[event_name]:
                self._subscribers[event_name].append(callback)

        def unsubscribe() -> None:
            self.unsubscribe(event_name, callback)

        return unsubscribe

    def unsubscribe(self, event_name: str, callback: EventCallback) -> None:
        with self._lock:
            callbacks = self._subscribers.get(event_name)
            if callbacks and callback in callbacks:
                callbacks.remove(callback)

    def emit(self, event_name: str, payload: Any = None) -> None:
        with self._lock:
            callbacks = list(self._subscribers.get(event_name, ()))
            wildcard = list(self._subscribers.get("*", ()))

        for cb in callbacks + wildcard:
            try:
                cb(event_name, payload)
            except Exception:
                logger.exception("Event subscriber failed for '%s'", event_name)
