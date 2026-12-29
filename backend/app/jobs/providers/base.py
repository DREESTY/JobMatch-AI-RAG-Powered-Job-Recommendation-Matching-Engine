"""Common interface and HTTP client of all job providers."""

import logging
import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Literal, TypeVar

import httpx
from pydantic import ValidationError

from app.core.config import Settings
from app.jobs.schemas import ProviderJob, ProviderQuery, SourceType

logger = logging.getLogger(__name__)

ErrorKind = Literal[
    "timeout", "rate_limited", "auth", "unavailable", "invalid_response", "not_found"
]
ListingStatus = Literal["active", "closed", "unknown"]

_T = TypeVar("_T")

USER_AGENT = "JobMatchAI/1.0"
_MAX_RESPONSE_BYTES = 40 * 1024 * 1024
_MAX_WAIT_SECONDS = 60.0


class ProviderError(Exception):
    """A provider failure. Messages never contain URLs, which may hold credentials."""

    def __init__(self, kind: ErrorKind, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str
    homepage: str
    documentation: str
    coverage: str
    terms: str
    sync_interval: timedelta
    # Pause between two requests.
    request_interval: float = 1.0
    # Environment variables that must be set before the provider can be used.
    credentials: tuple[str, ...] = ()
    supports_search: bool = False
    # A successful fetch returns every open listing, so a missing one was closed.
    complete_feed: bool = False
    # ATS_EMPLOYER: listings come from the boards of the employers themselves.
    source_type: SourceType = "JOB_AGGREGATOR"
    # Budget over a rolling day, below the limit of the provider.
    daily_requests: int | None = None


@dataclass
class Page:
    """Listings of one response. Unusable ones are counted, never repaired."""

    jobs: list[ProviderJob] = field(default_factory=list)
    invalid: int = 0
    # For providers that read one board per employer:
    board: str | None = None
    board_complete: bool = False
    board_error: ProviderError | None = None
    published: int = 0
    # Listings that are still published but were not read again.
    still_open: list[str] = field(default_factory=list)


class ProviderClient:
    """HTTP client with timeouts, pacing, and retries with exponential backoff."""

    def __init__(
        self,
        settings: Settings,
        request_interval: float = 0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int | None = None,
    ):
        self._http = httpx.Client(
            timeout=settings.job_request_timeout_seconds,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
            max_redirects=3,
            transport=transport,
        )
        self._retries = settings.job_max_retries if max_retries is None else max_retries
        self._interval = request_interval
        self._sleep = sleep
        self._last_request: float | None = None
        self.requests = 0

    def __enter__(self) -> "ProviderClient":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", url, params=params)

    def post(self, url: str, json: dict[str, Any]) -> Any:
        return self.request("POST", url, json=json)

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        accept: tuple[int, ...] = (),
    ) -> Any:
        """Send a request and return the decoded JSON body.

        A status in ``accept`` is returned as the bare number instead of raised.
        """
        attempt = 0
        while True:
            self._pace()
            wait: float | None = None
            try:
                self.requests += 1
                response = self._http.request(method, url, params=params, json=json)
            except httpx.TimeoutException:
                error = ProviderError("timeout", "The provider did not answer in time.")
            except httpx.HTTPError as exc:
                error = ProviderError(
                    "unavailable", f"The provider could not be reached ({type(exc).__name__})."
                )
            else:
                if response.status_code in accept:
                    return response.status_code
                if response.is_success:
                    return self._decode(response)
                error = _status_error(response.status_code)
                if error.kind in {"auth", "invalid_response", "not_found"}:
                    raise error
                wait = _retry_after(response)
                if wait is not None and wait > _MAX_WAIT_SECONDS:
                    raise error  # the scheduler comes back later
            if attempt >= self._retries:
                raise error
            backoff = min(2.0**attempt + random.random(), _MAX_WAIT_SECONDS)  # noqa: S311
            self._sleep(max(wait or 0.0, backoff))
            attempt += 1

    def _pace(self) -> None:
        now = time.monotonic()
        if (
            self._last_request is not None
            and (rest := self._last_request + self._interval - now) > 0
        ):
            self._sleep(rest)
        self._last_request = time.monotonic()

    @staticmethod
    def _decode(response: httpx.Response) -> Any:
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise ProviderError("invalid_response", "The response is too large.")
        try:
            return response.json()
        except ValueError:
            raise ProviderError("invalid_response", "The response is not valid JSON.") from None


def _status_error(status: int) -> ProviderError:
    if status in {401, 403}:
        return ProviderError("auth", f"The provider refused access (HTTP {status}).")
    if status in {404, 410}:
        return ProviderError("not_found", f"The address does not exist (HTTP {status}).")
    if status == 429:
        return ProviderError("rate_limited", "The request limit of the provider was reached.")
    if status >= 500 or status == 408:
        return ProviderError("unavailable", f"The provider has a problem (HTTP {status}).")
    return ProviderError(
        "invalid_response", f"Unexpected answer from the provider (HTTP {status})."
    )


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        moment = parsedate_to_datetime(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - datetime.now(UTC)).total_seconds())


class JobProvider(ABC):
    """One external source of jobs.

    Subclasses describe themselves in ``info``, page through the official API in
    ``fetch`` and translate one listing at a time in ``normalise``.
    """

    info: ProviderInfo

    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def configured(self) -> bool:
        """Whether the required credentials are present."""
        return True

    @abstractmethod
    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        """Yield the current listings page by page."""

    def search(self, client: ProviderClient, query: ProviderQuery) -> Iterator[Page]:
        """Yield listings for a live search. Only if ``info.supports_search``."""
        raise NotImplementedError

    def check(self, client: ProviderClient, external_ids: list[str]) -> dict[str, ListingStatus]:
        """Ask whether listings are still open. Providers without such an API return {}."""
        return {}

    @abstractmethod
    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        """Translate one listing. Raises KeyError, TypeError or ValueError if unusable."""

    def page(self, listings: object) -> Page:
        """Normalise a list of listings, isolating the broken ones."""
        if not isinstance(listings, list):
            raise ProviderError("invalid_response", "The response has an unexpected structure.")
        page = Page()
        for raw in listings:
            try:
                page.jobs.append(self.normalise(raw))
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
                page.invalid += 1
                fields = (
                    ", ".join(str(e["loc"][0]) for e in exc.errors() if e["loc"])
                    if isinstance(exc, ValidationError)
                    else type(exc).__name__
                )
                logger.debug("%s: skipped a listing (%s)", self.info.key, fields)
        return page


def field_of(payload: object, key: str) -> Any:
    """A required top-level field of a response."""
    if not isinstance(payload, dict) or key not in payload:
        raise ProviderError("invalid_response", "The response has an unexpected structure.")
    return payload[key]


def text_or_none(value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def from_timestamp(value: object) -> datetime | None:
    if value in (None, "", 0):
        return None
    return datetime.fromtimestamp(float(str(value)), UTC)


def from_iso(value: object) -> datetime | None:
    """Parse an ISO date. Dates without an offset are taken as UTC."""
    if not value:
        return None
    # Python reads at most six fractional digits; Jooble sends seven.
    head, dot, tail = str(value).partition(".")
    if dot:
        digits = len(tail) - len(tail.lstrip("0123456789"))
        tail = f".{tail[: min(digits, 6)]}{tail[digits:]}"
    moment = datetime.fromisoformat((head + tail).replace("Z", "+00:00"))
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment


def first_known(values: Iterable[str], mapping: Mapping[str, _T]) -> _T | None:
    """The mapping's value for the first recognised label."""
    for value in values:
        key = " ".join(str(value).lower().replace("-", " ").replace("_", " ").split())
        if key in mapping:
            return mapping[key]
    return None
