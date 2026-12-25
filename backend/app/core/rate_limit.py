import threading
import time
from collections import defaultdict, deque

from app.core.errors import RateLimitedError


class FailureLimiter:
    """Blocks a key after too many recent failures. In-memory, so per process."""

    def __init__(self, max_failures: int, window_seconds: float):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        with self._lock:
            attempts = self._failures.get(key)
            if not attempts:
                return
            cutoff = time.monotonic() - self.window_seconds
            while attempts and attempts[0] < cutoff:
                attempts.popleft()
            if not attempts:
                del self._failures[key]
            elif len(attempts) >= self.max_failures:
                raise RateLimitedError("Too many failed attempts. Try again in a few minutes.")

    def record_failure(self, key: str) -> None:
        with self._lock:
            self._failures[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


login_limiter = FailureLimiter(max_failures=8, window_seconds=600)
