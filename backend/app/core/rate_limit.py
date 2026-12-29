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


class RequestLimiter:
    """Allows a number of requests per key in a sliding window. Also per process."""

    def __init__(self, max_requests: int, window_seconds: float, message: str):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.message = message
        self._requests: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._requests) > 10_000:
                self._requests = {
                    k: v for k, v in self._requests.items() if v[-1] > now - self.window_seconds
                }
            recent = self._requests.setdefault(key, deque())
            while recent and recent[0] < now - self.window_seconds:
                recent.popleft()
            if len(recent) >= self.max_requests:
                raise RateLimitedError(self.message)
            recent.append(now)

    def clear(self) -> None:
        with self._lock:
            self._requests.clear()


# Behind the frontend's proxy all visitors share one address, hence the generous limit.
search_limiter = RequestLimiter(240, 60, "Too many searches. Please wait a minute.")
live_search_limiter = RequestLimiter(
    10, 3600, "You have used your live searches for now. Please try again in an hour."
)
# For each email address and, more generously, for each client. Known and unknown addresses are
# counted alike, so the limit does not reveal which accounts exist.
reset_address_limiter = RequestLimiter(
    5, 3600, "Too many requests for this address. Please try again in an hour."
)
reset_client_limiter = RequestLimiter(300, 3600, "Too many requests. Please try again in an hour.")
token_limiter = RequestLimiter(600, 600, "Too many attempts. Please try again in ten minutes.")
login_limiter = FailureLimiter(max_failures=8, window_seconds=600)
