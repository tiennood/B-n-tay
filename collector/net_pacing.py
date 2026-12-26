"""
net_pacing.py -- "network behaviour" helpers for the harvesters.

Encodes how a careful browser would talk to Roblox so the API path is not
rate-limited into 429s:

  * per-exit pacing        : one in-flight request per xray port at a time,
                             minimum gap between requests per port
  * jittered exponential backoff: on 429 retry after base*2^n + U(0, jitter)
                             (max backoff cap), honour Retry-After
  * request shuffle        : never hit the same account back-to-back
  * optional proxy rotation: pick next healthy exit from a list on failure

Used by collect_api_bulk.py (see --pacing / --max-backoff).
"""
from __future__ import annotations

import random
import threading
import time
from contextlib import contextmanager
from typing import Callable


class Pacing:
    def __init__(self, min_gap: float = 1.6, max_backoff: float = 45.0, jitter: float = 1.5, seed: int | None = None):
        self.min_gap = min_gap
        self.max_backoff = max_backoff
        self.jitter = jitter
        self._locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._rng = random.Random(seed)

    def _lock(self, key: str) -> threading.Lock:
        if key not in self._locks:
            self._locks[key] = threading.Lock()
        return self._locks[key]

    @contextmanager
    def slot(self, key: str):
        """One in-flight request per key (port or account), with minimum gap."""
        with self._lock(key):
            wait = self.min_gap - (time.time() - self._last.get(key, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._last[key] = time.time()
            yield

    def backoff(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after:
            delay = min(self.max_backoff, max(0.0, retry_after)) + self._rng.uniform(0, self.jitter)
        else:
            delay = min(self.max_backoff, (1.5 * (2 ** attempt))) + self._rng.uniform(0, self.jitter)
        return delay


def with_backoff(fn: Callable[[], "object"], pacing: Pacing, key: str, max_attempts: int = 5, on_rate_limit: Callable[[int], None] | None = None):
    """Run fn() (which returns a requests.Response) retrying only on HTTP 429 / 5xx."""
    last = None
    for attempt in range(max_attempts):
        with pacing.slot(key):
            last = fn()
        code = getattr(last, "status_code", 0)
        if code != 429 and code < 500:
            return last
        ra = None
        try:
            ra = float(getattr(last, "headers", {}).get("Retry-After", ""))
        except Exception:
            ra = None
        if on_rate_limit:
            on_rate_limit(code)
        time.sleep(pacing.backoff(attempt, ra))
    return last
