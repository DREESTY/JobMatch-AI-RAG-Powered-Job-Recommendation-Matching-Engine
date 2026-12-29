"""Public job boards that employers publish through their applicant tracking system.

One provider covers one system and reads the boards of all employers in the company
directory (``company_boards``). A new employer therefore needs a directory entry and no
code; a new system needs one subclass with ``read_board``, ``place`` and ``normalise``.

Only documented endpoints for published vacancies are used, and nothing is submitted.
"""

import re
from abc import abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, ClassVar
from urllib.parse import quote, urlsplit

from app.core.config import Settings
from app.jobs.preprocessing import html_to_text
from app.jobs.providers.base import (
    JobProvider,
    Page,
    ProviderClient,
    ProviderError,
    ProviderInfo,
    field_of,
    first_known,
    from_iso,
    from_timestamp,
    text_or_none,
)
from app.jobs.schemas import ProviderJob, SalaryPeriod, SourceType
from app.utils.levels import (
    ExperienceLevel,
    RemoteStatus,
    detect_employment_type,
    detect_level,
    detect_remote_status,
)
from app.utils.places import country_name, normalise_location

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_ATS_HOSTS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "workable.com",
)  # fmt: skip
_WORKPLACES: dict[str, RemoteStatus] = {
    "remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on site": "onsite",
}  # fmt: skip


@dataclass(frozen=True)
class Board:
    identifier: str
    company: str
    careers_url: str


@dataclass(frozen=True)
class PlaceOfWork:
    location: str | None
    countries: tuple[str, ...] = ()
    remote_status: RemoteStatus | None = None


def source_type_of(url: str) -> SourceType:
    """Whether a vacancy page is on the employer's own website or hosted by the ATS."""
    host = (urlsplit(url).hostname or "").lower()
    hosted = any(host == name or host.endswith(f".{name}") for name in _ATS_HOSTS)
    return "ATS_EMPLOYER" if hosted else "DIRECT_EMPLOYER"


class AtsProvider(JobProvider):
    # Address of the board as candidates see it.
    board_page: ClassVar[str]

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.boards: list[Board] = []
        # Publication dates of the listings that are already stored, by external id.
        self.known: dict[str, datetime | None] = {}
        self._markets = {country_name(code) or code for code in settings.job_sync_countries}

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        """Read every board. A board that fails does not stop the others."""
        for board in self.boards:
            try:
                yield from self.read_board(client, board)
            except ProviderError as exc:
                yield Page(board=board.identifier, board_error=exc)
                if exc.kind == "rate_limited":
                    raise

    @abstractmethod
    def read_board(self, client: ProviderClient, board: Board) -> Iterator[Page]:
        """Yield the relevant listings; the last page has ``board_complete`` set."""

    @abstractmethod
    def place(self, raw: dict[str, Any]) -> PlaceOfWork:
        """Where a listing is, without reading the rest of it."""

    def count_published(self, client: ProviderClient, board: Board) -> int:
        """Prove that a board exists. Raises ProviderError if it does not."""
        for page in self.read_board(client, board):
            if page.board_complete:
                return page.published
        return 0

    def board_listings(self, board: Board, listings: object) -> Page:
        """A complete board as one page, reduced to the configured markets."""
        if not isinstance(listings, list):
            raise ProviderError("invalid_response", "The response has an unexpected structure.")
        relevant = [
            {**raw, "_board": board}
            for raw in listings
            if isinstance(raw, dict) and self.is_relevant(raw)
        ]
        page = self.page(relevant)
        page.board, page.board_complete, page.published = board.identifier, True, len(listings)
        return page

    def is_relevant(self, raw: dict[str, Any]) -> bool:
        """In a configured country, or remote without naming another country."""
        try:
            place = self.place(raw)
        except (KeyError, TypeError, AttributeError):
            return True  # counted as invalid when it is read
        found = normalise_location(place.location, list(place.countries)).countries
        if found:
            return bool(self._markets & set(found))
        return place.remote_status == "remote"

    def listing(
        self, raw: dict[str, Any], external_id: str, url: str, **fields: Any
    ) -> ProviderJob:
        """Fields that every ATS listing shares."""
        board: Board = raw["_board"]
        place = self.place(raw)
        return ProviderJob(
            # Identifiers are only unique within one board.
            external_id=f"{board.identifier}:{external_id}",
            company=board.company,
            location=place.location,
            countries=list(place.countries),
            remote_status=place.remote_status,
            source_url=url,
            source_type=source_type_of(url),
            ats_provider=self.info.key,
            board=board.identifier,
            careers_url=board.careers_url,
            **fields,
        )


def _employer_info(
    key: str, name: str, homepage: str, documentation: str, request_interval: float = 0.5
) -> ProviderInfo:
    return ProviderInfo(
        key=key,
        name=name,
        homepage=homepage,
        documentation=documentation,
        coverage="Employers in the company directory that publish their vacancies here",
        terms="Public API for published vacancies, no credentials. Applications are made on "
        "the employer's page.",
        sync_interval=timedelta(hours=6),
        source_type="ATS_EMPLOYER",
        request_interval=request_interval,
    )


class GreenhouseProvider(AtsProvider):
    info = _employer_info(
        "greenhouse", "Greenhouse", "https://www.greenhouse.com",
        "https://developers.greenhouse.io/job-board.html",
    )  # fmt: skip
    board_page = "https://job-boards.greenhouse.io/{}"

    def read_board(self, client: ProviderClient, board: Board) -> Iterator[Page]:
        payload = client.get(
            f"https://boards-api.greenhouse.io/v1/boards/{quote(board.identifier)}/jobs",
            {"content": "true"},
        )
        yield self.board_listings(board, field_of(payload, "jobs"))

    def place(self, raw: dict[str, Any]) -> PlaceOfWork:
        location = text_or_none((raw.get("location") or {}).get("name"))
        # The API has no field for the work mode; some employers write it in the location.
        return PlaceOfWork(location, (), detect_remote_status(f"{raw['title']} {location or ''}"))

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        departments = [d["name"] for d in raw.get("departments") or [] if d.get("name")]
        url = raw["absolute_url"]
        return self.listing(
            raw,
            str(raw["id"]),
            url,
            title=raw["title"][:200],
            description=html_to_text(raw["content"])[:30000],
            # The application form is part of the job page.
            application_url=url,
            department=", ".join(departments)[:200] or None,
            category_hint=" ".join(departments),
            published_at=from_iso(raw.get("first_published") or raw.get("updated_at")),
            date_is_update=not raw.get("first_published"),
            expires_at=from_iso(raw.get("application_deadline")),
        )


class LeverProvider(AtsProvider):
    info = _employer_info(
        "lever", "Lever", "https://www.lever.co", "https://github.com/lever/postings-api"
    )
    board_page = "https://jobs.lever.co/{}"
    api = "https://api.lever.co/v0/postings"

    _PERIODS: ClassVar[dict[str, SalaryPeriod]] = {
        "per year salary": "year", "per month salary": "month", "per week salary": "week",
        "per day wage": "day", "per hour wage": "hour",
    }  # fmt: skip

    def read_board(self, client: ProviderClient, board: Board) -> Iterator[Page]:
        payload = client.get(f"{self.api}/{quote(board.identifier)}", {"mode": "json"})
        yield self.board_listings(board, payload)

    def place(self, raw: dict[str, Any]) -> PlaceOfWork:
        categories = raw["categories"]
        places = categories.get("allLocations") or [categories.get("location") or ""]
        country = raw.get("country")
        return PlaceOfWork(
            text_or_none("; ".join(places)),
            # The country belongs to the first location only.
            (country,) if country and len(places) == 1 else (),
            first_known([raw.get("workplaceType") or ""], _WORKPLACES),
        )

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        categories = raw["categories"]
        commitment = categories.get("commitment") or ""
        sections = [raw.get("descriptionPlain") or html_to_text(raw.get("description") or "")]
        sections += [
            f"{part['text']}\n{html_to_text(part['content'])}" for part in raw.get("lists") or []
        ]
        sections.append(raw.get("additionalPlain") or "")
        pay = raw.get("salaryRange") or {}
        period = first_known([pay.get("interval") or ""], self._PERIODS)
        stated = bool(period and pay.get("currency"))
        groups = [g for g in (categories.get("department"), categories.get("team")) if g]
        return self.listing(
            raw,
            raw["id"],
            raw["hostedUrl"],
            title=raw["text"][:200],
            description="\n\n".join(part.strip() for part in sections if part.strip())[:30000],
            application_url=raw.get("applyUrl") or raw["hostedUrl"],
            department=" / ".join(dict.fromkeys(groups))[:200] or None,
            category_hint=" ".join(groups),
            # "On-roll" is the Indian term for a permanent employee.
            employment_type="full_time"
            if commitment.lower().strip() == "on-roll"
            else detect_employment_type(commitment),
            experience_level=detect_level(commitment),
            salary_min=(pay.get("min") or None) if stated else None,
            salary_max=(pay.get("max") or None) if stated else None,
            salary_currency=pay["currency"] if stated else None,
            salary_period=period if stated else None,
            published_at=from_timestamp((raw.get("createdAt") or 0) / 1000),
        )


class LeverEuProvider(LeverProvider):
    """Boards of employers whose Lever account is hosted in the EU."""

    info = _employer_info(
        "lever_eu", "Lever (EU)", "https://www.lever.co", "https://github.com/lever/postings-api"
    )
    board_page = "https://jobs.eu.lever.co/{}"
    api = "https://api.eu.lever.co/v0/postings"


class AshbyProvider(AtsProvider):
    info = _employer_info(
        "ashby", "Ashby", "https://www.ashbyhq.com",
        "https://developers.ashbyhq.com/docs/public-job-posting-api",
    )  # fmt: skip
    board_page = "https://jobs.ashbyhq.com/{}"

    def read_board(self, client: ProviderClient, board: Board) -> Iterator[Page]:
        payload = client.get(
            f"https://api.ashbyhq.com/posting-api/job-board/{quote(board.identifier)}",
            {"includeCompensation": "true"},
        )
        listings = field_of(payload, "jobs")
        if isinstance(listings, list):
            # Unlisted postings are only meant for people who have the link.
            listings = [raw for raw in listings if raw.get("isListed") is not False]
        yield self.board_listings(board, listings)

    def place(self, raw: dict[str, Any]) -> PlaceOfWork:
        entries = [raw, *(raw.get("secondaryLocations") or [])]
        places = [entry["location"] for entry in entries if entry.get("location")]
        countries = [
            ((entry.get("address") or {}).get("postalAddress") or {}).get("addressCountry")
            for entry in entries
        ]
        known = tuple(str(country) for country in countries if country)
        location = text_or_none("; ".join(places))
        # isRemote is also true for hybrid jobs, so only workplaceType is conclusive.
        mode = first_known([raw.get("workplaceType") or ""], _WORKPLACES)
        return PlaceOfWork(
            location,
            known if len(known) == len(entries) else (),
            mode or detect_remote_status(location or ""),
        )

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        groups = [g for g in (raw.get("department"), raw.get("team")) if g]
        kind = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw.get("employmentType") or "")
        pay = (raw.get("compensation") or {}).get("compensationTierSummary")
        return self.listing(
            raw,
            raw["id"],
            raw["jobUrl"],
            title=raw["title"][:200],
            description=html_to_text(raw.get("descriptionHtml") or raw["descriptionPlain"])[:30000],
            application_url=raw.get("applyUrl") or raw["jobUrl"],
            department=" / ".join(dict.fromkeys(groups))[:200] or None,
            category_hint=" ".join(groups),
            employment_type=detect_employment_type(kind),
            salary_text=(text_or_none(pay) or "")[:200] or None,
            published_at=from_iso(raw.get("publishedAt")),
        )


# Levels as named by LinkedIn, which several systems use. "Associate" and "Executive" are
# left out: Indian employers use them for ordinary positions at any level.
_LINKEDIN_LEVELS: dict[str, ExperienceLevel] = {
    "internship": "intern", "entry level": "entry", "mid senior level": "mid", "director": "lead",
}  # fmt: skip


class SmartRecruitersProvider(AtsProvider):
    info = _employer_info(
        "smartrecruiters", "SmartRecruiters", "https://www.smartrecruiters.com",
        "https://developers.smartrecruiters.com/docs/posting-api", request_interval=0.25,
    )  # fmt: skip
    board_page = "https://careers.smartrecruiters.com/{}"

    _API = "https://api.smartrecruiters.com/v1/companies"
    _PAGE_SIZE = 100
    # Descriptions need one request each. Large employers are completed over several runs.
    _DETAILS_PER_BOARD = 60
    _DETAILS_PER_RUN = 400

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        self._details_left = self._DETAILS_PER_RUN
        yield from super().fetch(client)

    def read_board(self, client: ProviderClient, board: Board) -> Iterator[Page]:
        base = f"{self._API}/{quote(board.identifier)}/postings"
        listed = [
            raw
            for code in self.settings.job_sync_countries
            for raw in self._list(client, base, code.lower())
        ]
        wanted: list[dict[str, Any]] = []
        still_open: list[str] = []
        for raw in listed:
            key = f"{board.identifier}:{raw['id']}"
            if key in self.known and self.known[key] == from_iso(raw.get("releasedDate")):
                still_open.append(key)
            else:
                wanted.append(raw)
                if key in self.known:
                    still_open.append(key)  # stays open even if its text is read later
        allowance = min(self._DETAILS_PER_BOARD, self._details_left)
        self._details_left -= min(len(wanted), allowance)
        details = []
        for raw in wanted[:allowance]:
            detail = client.request("GET", f"{base}/{quote(str(raw['id']))}", accept=(404,))
            if isinstance(detail, dict):
                details.append({**detail, "_board": board})
        page = self.page(details)
        page.board, page.board_complete, page.published = board.identifier, True, len(listed)
        page.still_open = still_open
        yield page

    def _list(self, client: ProviderClient, base: str, country: str) -> Iterable[dict[str, Any]]:
        offset = 0
        while True:
            payload = client.get(
                base, {"country": country, "limit": self._PAGE_SIZE, "offset": offset}
            )
            content = field_of(payload, "content")
            yield from content
            offset += self._PAGE_SIZE
            if len(content) < self._PAGE_SIZE or offset >= 2000:
                return

    def count_published(self, client: ProviderClient, board: Board) -> int:
        # An unknown company is answered with an empty list instead of an error.
        payload = client.get(f"{self._API}/{quote(board.identifier)}/postings", {"limit": 1})
        total = int(field_of(payload, "totalFound"))
        if total == 0:
            raise ProviderError("not_found", "The board does not exist or has no vacancies.")
        return total

    def place(self, raw: dict[str, Any]) -> PlaceOfWork:
        where = raw["location"]
        mode: RemoteStatus | None = (
            "remote" if where.get("remote") else "hybrid" if where.get("hybrid") else None
        )
        text = where.get("fullLocation") or ", ".join(
            part for part in (where.get("city"), where.get("region")) if part
        )
        country = where.get("country")
        return PlaceOfWork(text_or_none(text), (country,) if country else (), mode)

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        sections = (raw.get("jobAd") or {}).get("sections") or {}
        order = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")
        texts = [
            f"{part.get('title') or ''}\n{html_to_text(part['text'])}"
            for part in (sections.get(name) or {} for name in order)
            if part.get("text")
        ]
        department = (raw.get("department") or {}).get("label")
        function = (raw.get("function") or {}).get("label") or ""
        return self.listing(
            raw,
            str(raw["id"]),
            raw["postingUrl"],
            title=raw["name"][:200],
            description="\n\n".join(texts)[:30000],
            application_url=raw.get("applyUrl") or raw["postingUrl"],
            department=(department or "")[:200] or None,
            category_hint=f"{department or ''} {function}",
            employment_type=detect_employment_type(
                (raw.get("typeOfEmployment") or {}).get("label") or ""
            ),
            experience_level=first_known(
                [(raw.get("experienceLevel") or {}).get("id") or ""], _LINKEDIN_LEVELS
            ),
            published_at=from_iso(raw.get("releasedDate")),
        )


class WorkableProvider(AtsProvider):
    info = _employer_info(
        "workable", "Workable", "https://www.workable.com",
        "https://help.workable.com/hc/en-us/articles/115012771647", request_interval=3,
    )  # fmt: skip
    board_page = "https://apply.workable.com/{}/"

    def read_board(self, client: ProviderClient, board: Board) -> Iterator[Page]:
        payload = client.get(
            f"https://www.workable.com/api/accounts/{quote(board.identifier)}", {"details": "true"}
        )
        yield self.board_listings(board, field_of(payload, "jobs"))

    def place(self, raw: dict[str, Any]) -> PlaceOfWork:
        entries = raw.get("locations") or [raw]
        texts = [
            ", ".join(
                part
                for part in (e.get("city"), e.get("region") or e.get("state"), e.get("country"))
                if part
            )
            for e in entries
        ]
        countries = tuple(dict.fromkeys(e["country"] for e in entries if e.get("country")))
        return PlaceOfWork(
            text_or_none("; ".join(text for text in texts if text)),
            countries,
            "remote" if raw.get("telecommuting") else None,
        )

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        return self.listing(
            raw,
            raw["shortcode"],
            raw["url"],
            title=raw["title"][:200],
            description=html_to_text(raw["description"])[:30000],
            application_url=raw.get("application_url") or raw["url"],
            department=(raw.get("department") or "")[:200] or None,
            category_hint=f"{raw.get('department') or ''} {raw.get('function') or ''}",
            employment_type=detect_employment_type(raw.get("employment_type") or ""),
            experience_level=first_known([raw.get("experience") or ""], _LINKEDIN_LEVELS),
            published_at=from_iso(raw.get("published_on")),
        )


ATS_PROVIDER_CLASSES: tuple[type[AtsProvider], ...] = (
    GreenhouseProvider,
    LeverProvider,
    LeverEuProvider,
    AshbyProvider,
    SmartRecruitersProvider,
    WorkableProvider,
)
