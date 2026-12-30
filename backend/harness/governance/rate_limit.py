"""Configurable sliding-window rate limiter for agent workflow triggers."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-key rate limiter (default: 2 requests / 60s)."""

    def __init__(self, *, window_seconds: float = 60.0) -> None:
        self._window = float(window_seconds)
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, *, max_requests: int = 2) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        limit = max(1, int(max_requests))
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(self._window - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0
