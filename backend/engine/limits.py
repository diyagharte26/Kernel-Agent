"""Rate limits, kept in memory: the engine is one process, and a restart may forget them."""
from __future__ import annotations

import threading
import time
from collections import deque


class TooMany(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"Too many requests. Try again in {retry_after} seconds")
        self.retry_after = retry_after


class RateLimiter:
    """Sliding windows: at most `limit` events per `window` seconds for a key."""

    def __init__(self, capacity: int = 20_000):
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._capacity = capacity

    def _recent(self, key: str, window: float, now: float) -> deque[float]:
        events = self._events.get(key)
        if events is None:
            if len(self._events) >= self._capacity:         # bounded: forget the keys seen longest ago
                for old in list(self._events)[: self._capacity // 4]:
                    del self._events[old]
            events = self._events[key] = deque()
        while events and now - events[0] >= window:
            events.popleft()
        return events

    def check(self, key: str, limit: int, window: float) -> None:
        """Raise when the key is at its limit, without counting anything."""
        with self._lock:
            now = time.monotonic()
            events = self._recent(key, window, now)
            if len(events) >= limit:
                raise TooMany(max(1, int(window - (now - events[0])) + 1))

    def hit(self, key: str, limit: int, window: float) -> None:
        """Count one event, or raise when the key is at its limit."""
        with self._lock:
            now = time.monotonic()
            events = self._recent(key, window, now)
            if len(events) >= limit:
                raise TooMany(max(1, int(window - (now - events[0])) + 1))
            events.append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)
