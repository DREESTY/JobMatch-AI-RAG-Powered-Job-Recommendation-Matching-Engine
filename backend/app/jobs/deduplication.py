"""Recognise the same vacancy across sources without merging different ones.

A listing is compared in this order:

1. provider and external id: the listing is already known;
2. application URL without tracking parameters: the same page;
3. company and title: a candidate, accepted only if the locations do not contradict
   each other and the descriptions are nearly the same.
"""

import re
import unicodedata
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job, JobSource
from app.utils.text import stable_hash

_TRACKING = re.compile(r"^(utm_\w+|ref|referrer|source|src|gclid|fbclid|mc_\w+|trk|gh_src)$", re.I)
_LEGAL_FORMS = re.compile(
    r"\b(gmbh|ag|se|kg|co|inc|incorporated|llc|ltd|limited|plc|corp|corporation|company|bv|"
    r"sa|sas|sarl|srl|ab|as|oy|pvt|private|pte|ug|ev)\b"
)
# Share of common word sequences that two texts of one vacancy have.
_SAME_TEXT = 0.7
# The same board sometimes lists a vacancy again. Only a copy counts as a repost.
_REPOSTED_TEXT = 0.92
_SHINGLE = 4


def canonical_url(url: str) -> str:
    """The address without tracking parameters, for comparison only."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    if parts.port and parts.port not in {80, 443}:
        host = f"{host}:{parts.port}"
    path = parts.path.rstrip("/")
    if host.endswith((".lever.co", ".ashbyhq.com", ".workable.com")):
        # The application form is a page below the vacancy.
        path = re.sub(r"/(apply|application)$", "", path)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)]
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def dedupe_key(company: str, title: str) -> str:
    company = _LEGAL_FORMS.sub(" ", _plain(company))
    return stable_hash([" ".join(company.split()) or _plain(company), _plain(title)])


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    # Keep + and # so that C, C++ and C# stay different professions.
    return " ".join(re.sub(r"[^\w+#]+", " ", text).split())


def text_similarity(first: str, second: str, *, contained: bool = False) -> float:
    """Overlap of word sequences, 0-1.

    With ``contained``, the shorter text is measured against the longer one, because
    some sources only publish the beginning of a description.
    """
    a, b = _shingles(first), _shingles(second)
    if not a or not b:
        return 0.0
    common = len(a & b)
    return common / min(len(a), len(b)) if contained else common / len(a | b)


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _plain(text).split()
    if len(words) < _SHINGLE:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + _SHINGLE]) for i in range(len(words) - _SHINGLE + 1)}


def locations_compatible(first: Job, second: dict[str, object]) -> bool:
    """False if two listings name different places, as for one role in two cities."""
    a, b = first.location, second["location"]
    if not a or not b:
        return True
    places_a, places_b = set(_plain(str(a)).split()), set(_plain(str(b)).split())
    if places_a <= places_b or places_b <= places_a:
        return True
    # "Germany" and "Berlin, Germany" may be the same job, "Munich" and "Berlin" are not.
    countries_a = set(first.countries)
    countries_b = set(str(second["country"] or "").split(", ")) - {""}
    both_remote = first.remote_status == "remote" == second["remote_status"]
    return both_remote and bool(countries_a & countries_b)


def find_same_vacancy(
    db: Session, provider: str, canonical: str, key: str, fields: dict[str, object]
) -> Job | None:
    """An existing shared job that describes the same vacancy as a new listing."""
    by_url = db.scalar(
        select(Job).join(JobSource).where(JobSource.canonical_url == canonical).limit(1)
    )
    if by_url is not None:
        return by_url
    candidates: Iterable[Job] = db.scalars(
        select(Job)
        .where(Job.dedupe_key == key, Job.owner_id.is_(None))
        .order_by(Job.is_active.desc(), Job.id)
        .limit(20)
    )
    for job in candidates:
        if not locations_compatible(job, fields):
            continue
        same_board = any(source.provider == provider for source in job.sources)
        excerpt = job.description_is_excerpt or bool(fields["description_is_excerpt"])
        similarity = text_similarity(job.description, str(fields["description"]), contained=excerpt)
        if similarity >= (_REPOSTED_TEXT if same_board else _SAME_TEXT):
            return job
    return None
