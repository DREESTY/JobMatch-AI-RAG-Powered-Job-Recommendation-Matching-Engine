"""Job catalogue, ingestion and natural-language search."""

import logging
import re
from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, NotFoundError
from app.jobs.maintenance import derive
from app.jobs.preprocessing import build_job
from app.models import Job
from app.rag.retriever import JobRetriever
from app.repositories import jobs as job_repository
from app.schemas.jobs import (
    IngestResponse,
    JobCreate,
    JobFilters,
    JobSearchHit,
    JobSearchRequest,
    JobSummary,
    QueryInterpretation,
    RowError,
    SearchFilters,
)
from app.utils.levels import (
    EARLY_CAREER,
    EARLY_CAREER_YEARS,
    ExperienceLevel,
    detect_employment_type,
    detect_level,
    is_graduate_program,
)
from app.utils.places import find_place, place_in_query
from app.utils.skills import CATEGORY_OF, extract_skills, normalize_skill, normalize_skills
from app.utils.text import tokenize

logger = logging.getLogger(__name__)

# Share of the search relevance that comes from skills named in the query.
_SKILL_SHARE = 0.4
# Share that comes from the job title naming the role asked for.
_ROLE_SHARE = 0.3
# Points that decide the order between similarly relevant results, on the 0-100 scale.
_EARLY_CAREER_POINTS = 5
_EMPLOYER_POINTS = 3
# Words of a query that say nothing about the role.
_NOT_A_ROLE = frozenset(
    tokenize(
        """
        job jobs role roles position positions vacancy vacancies opening openings work
        working career careers hiring open directly direct employer employers company
        companies near around within remote remotely hybrid onsite office home wfh intern
        interns internship internships trainee fresher freshers graduate graduates grad
        entry level junior senior mid lead experienced experience years year full part time
        contract temporary freelance requiring using based programme program new latest
        recent looking find want need
        """
    )
)
# Found in the titles of very different occupations, so they count half.
_GENERIC_ROLES = {
    "engineer", "analyst", "manager", "associate", "assistant", "specialist", "consultant",
    "executive", "scientist", "officer", "coordinator", "architect", "expert",
}  # fmt: skip
# Titles use these for the same work.
_SAME_ROLE = {"developer": "engineer", "programmer": "engineer", "dev": "engineer"}
_REMOTE = re.compile(r"\b(remote|work from home|wfh)\b", re.I)
# Lowercase skill names in a query that are more likely to be plain English.
_AMBIGUOUS_QUERY_WORDS = {"rest", "express", "presentation", "bootstrap", "helm", "hive", "c"}


def get_job(db: Session, job_id: int, user_id: int | None) -> Job:
    job = job_repository.get_visible(db, job_id, user_id)
    if job is None:
        raise NotFoundError("Job not found.")
    return job


def ingest(
    db: Session,
    retriever: JobRetriever,
    records: list[JobCreate],
    *,
    source: str,
    owner_id: int | None,
    errors: list[RowError] | None = None,
) -> tuple[IngestResponse, list[Job]]:
    """Store new jobs, skip duplicates and update the search indexes."""
    known = job_repository.existing_hashes(db, owner_id)
    created: list[Job] = []
    for record in records:
        job = build_job(record, source=source, owner_id=owner_id)
        derive(job)
        if job.content_hash not in known:
            known.add(job.content_hash)
            created.append(job)
    db.add_all(created)
    db.commit()
    indexed = retriever.sync(db)
    response = IngestResponse(
        created=len(created),
        duplicates=len(records) - len(created),
        errors=errors or [],
        indexed_jobs=indexed,
    )
    return response, created


def delete_job(db: Session, retriever: JobRetriever, job_id: int, user_id: int) -> None:
    job = get_job(db, job_id, user_id)
    if job.owner_id != user_id:
        raise ForbiddenError("Only jobs that you imported can be deleted.")
    db.delete(job)
    db.commit()
    retriever.sync(db)


def interpret_query(query: str, locations: list[str]) -> QueryInterpretation:
    """Read skills, seniority, employment type and location from a search query."""
    typed = [
        name
        for token in tokenize(query)
        if token not in _AMBIGUOUS_QUERY_WORDS and (name := normalize_skill(token)) in CATEGORY_OF
    ]
    employment_type = detect_employment_type(query)
    level = detect_level(query)
    if employment_type == "internship":
        level = None  # already covered, and more precisely
    known = place_in_query(query)
    return QueryInterpretation(
        skills=normalize_skills([*extract_skills(query), *typed]),
        experience_level=level,
        employment_type=employment_type,
        location=known[0].name if known else _catalogue_place(query, locations),
        remote=bool(_REMOTE.search(query)),
        graduate_program=is_graduate_program(query),
    )


def _catalogue_place(query: str, locations: list[str]) -> str | None:
    """A smaller place that occurs in the catalogue. Needs "in" or "near" before it,
    because many town names are also ordinary words."""
    places = {part.strip() for location in locations for part in re.split(r",| - ", location)}
    return next(
        (
            place
            for place in sorted(places, key=lambda p: (-len(p), p))
            if len(place) > 2
            and place.lower() != "remote"
            and re.search(rf"\b(in|near|around)\s+{re.escape(place)}\b", query, re.I)
        ),
        None,
    )


def _role_words(text: str) -> set[str]:
    words = tokenize(text.replace("-", " "))
    singular = (word[:-1] if len(word) > 3 and word.endswith("s") else word for word in words)
    return {_SAME_ROLE.get(word, word) for word in singular}


def _role_in(query: str, understood: QueryInterpretation) -> set[str]:
    """The words of a query that name the occupation, e.g. "backend" and "engineer"."""
    place = find_place(understood.location or "")
    known = " ".join([*understood.skills, understood.location or "", place.name if place else ""])
    rest = {word for word in tokenize(query.replace("-", " ")) if word not in _NOT_A_ROLE}
    if place:  # also covers other spellings, such as Bangalore
        rest = {word for word in rest if find_place(word) is None}
    skills = {word for word in rest if normalize_skill(word) in understood.skills}
    return _role_words(" ".join(rest - skills)) - _role_words(known)


def _role_fit(role: set[str], title: str) -> float:
    def weight(words: set[str]) -> int:
        return sum(1 if word in _GENERIC_ROLES else 2 for word in words)

    return weight(role & _role_words(title)) / weight(role)


def _constraints(
    chosen: JobFilters, understood: QueryInterpretation
) -> Iterator[tuple[SearchFilters, str | None]]:
    """The filters to try in turn, from exact to loose, with a note for the user."""
    explicit = SearchFilters(**chosen.model_dump())
    place = find_place(understood.location or "")
    if place and "India" not in place.countries:
        # "AI engineer in Berlin" asks for a place outside the preselected market.
        explicit.market = ""
    levels: tuple[ExperienceLevel, ...] = ()
    if not explicit.experience_level and understood.experience_level:
        level = understood.experience_level
        # Employers use "entry level" and "junior" for the same jobs.
        levels = ("entry", "junior") if level in {"entry", "junior"} else (level,)
    inferred = explicit.model_copy(
        update={
            "levels": levels,
            "graduate_program": explicit.graduate_program or understood.graduate_program,
            "employment_type": explicit.employment_type or understood.employment_type,
            "location": explicit.location or understood.location or "",
            "remote_only": explicit.remote_only or understood.remote,
        }
    )
    yield inferred, None
    wider = inferred
    if place and place.is_city and not explicit.location:
        country = next(iter(place.countries))
        wider = inferred.model_copy(update={"location": country})
        yield wider, f"No close match in {place.name}, so this shows jobs open to {country}."
    unlevelled = wider.model_copy(
        update={
            "levels": (),
            "graduate_program": explicit.graduate_program,
            "employment_type": explicit.employment_type,
        }
    )
    if unlevelled != wider:
        where = f"in {place.name} or " if place and wider is not inferred else ""
        yield unlevelled, f"No close match {where}at this level, so those conditions were ignored."
    if unlevelled != explicit:
        yield explicit, "No close match for all of this, so level, type and location were ignored."


def _order_points(job: JobSummary) -> int:
    early = job.experience_level in EARLY_CAREER and (job.min_years or 0) <= EARLY_CAREER_YEARS
    employer = job.source_type in {"DIRECT_EMPLOYER", "ATS_EMPLOYER"}
    return _EARLY_CAREER_POINTS * early + _EMPLOYER_POINTS * employer


def search(
    db: Session, retriever: JobRetriever, request: JobSearchRequest, user_id: int | None
) -> tuple[list[JobSearchHit], int, QueryInterpretation]:
    retriever.sync(db, wait=False)
    explicit = request.filters
    locations = job_repository.distinct_values(db, user_id)["locations"]
    understood = interpret_query(request.query, locations)

    role = _role_in(request.query, understood)
    allowed: dict[int, str] = {}
    for filters, note in _constraints(explicit, understood):
        found = retriever.indexed(job_repository.visible_hashes(db, user_id, filters))
        if not found:
            continue
        # Jobs of another occupation are no answer, even if place and level are right.
        titles = job_repository.visible_titles(db, user_id, filters) if role else {}
        fits = not role or any(_role_fit(role, titles.get(id_, "")) >= 0.5 for id_ in found)
        if fits or not allowed:
            allowed = found
            understood.relaxation = note
        if fits:
            break
    if not allowed:
        return [], 0, understood

    result = retriever.retrieve(
        retriever.embeddings.embed([request.query]),
        f"{request.query} {' '.join(understood.skills)}",
        allowed,
        limit=max(len(allowed), 1),
    )
    keyword_hits = {job_id for job_id, _ in result.keyword}
    similarity = dict(result.semantic)
    kept = [
        (job_id, score)
        for job_id, score in result.fused
        if job_id in keyword_hits or similarity[job_id] >= retriever.embeddings.min_query_similarity
    ]
    if not kept:
        return [], 0, understood

    jobs = job_repository.get_many(db, [job_id for job_id, _ in kept], with_description=False)
    best = max(score for _, score in kept)
    hits: list[JobSearchHit] = []
    for job_id, score in kept:
        job = jobs[job_id]
        offered = {*job.required_skills, *job.preferred_skills}
        matched = [skill for skill in understood.skills if skill in offered]
        relevance = score / best
        if understood.skills:
            coverage = len(matched) / len(understood.skills)
            relevance = (1 - _SKILL_SHARE) * relevance + _SKILL_SHARE * coverage
        if role:
            relevance = (1 - _ROLE_SHARE) * relevance + _ROLE_SHARE * _role_fit(role, job.title)
        hits.append(
            JobSearchHit(
                job=JobSummary.model_validate(job),
                relevance=round(relevance * 100, 1),
                matched_query_skills=matched,
                match_score=None,
            )
        )
    hits.sort(key=lambda hit: (-hit.relevance - _order_points(hit.job), hit.job.id))
    if request.sort == "newest":
        hits.sort(
            key=lambda hit: hit.job.source_published_at or hit.job.first_seen_at, reverse=True
        )
    elif request.sort not in {"relevance", "priority"}:
        hits.sort(key=lambda hit: getattr(hit.job, request.sort).lower())
    start = (request.page - 1) * request.page_size
    return hits[start : start + request.page_size], len(hits), understood
