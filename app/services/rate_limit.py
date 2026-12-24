"""A limit on how often one account may call the API (24 Dec 2026).

The morning of 24 Dec one driver's phone, in a loop, called the API seven times a second for hours, starved the
function's threads and left the database pooler with nothing for anyone else. Nothing on the server could stop it.
This is the standard answer: a sliding window a caller, in memory, checked before any work is done. It is per
instance -- Vercel's Fluid instances share nothing -- which is enough, because one caller's requests mostly land on
one warm instance, and a flood split across several is still cut to a few times the limit instead of running free.
A request over the limit is answered 429 with Retry-After and costs no thread and no database connection.
"""
from __future__ import annotations

import threading
import time
from collections import deque

WINDOW_SECONDS = 60.0
KEEP_CALLERS = 2000   # callers remembered at most; the quietest are forgotten first


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> tuple[bool, int]:
        """Whether this call may go ahead, and if not, how many seconds to wait. Counts the call when allowed."""
        if self.per_minute <= 0:
            return True, 0
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                if len(self._hits) >= KEEP_CALLERS:
                    self._forget(now)
                hits = self._hits[key] = deque()
            while hits and now - hits[0] >= WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False, max(1, int(WINDOW_SECONDS - (now - hits[0])) + 1)
            hits.append(now)
            return True, 0

    def count(self, key: str, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.get(key) or ()
            return sum(1 for at in hits if now - at < WINDOW_SECONDS)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _forget(self, now: float) -> None:
        stale = [key for key, hits in self._hits.items() if not hits or now - hits[-1] >= WINDOW_SECONDS]
        for key in stale:
            del self._hits[key]
        if len(self._hits) >= KEEP_CALLERS:   # everyone is busy: drop the quietest half
            for key in sorted(self._hits, key=lambda k: len(self._hits[k]))[: KEEP_CALLERS // 2]:
                del self._hits[key]
