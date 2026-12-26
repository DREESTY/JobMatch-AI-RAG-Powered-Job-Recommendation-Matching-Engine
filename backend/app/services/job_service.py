"""Job catalogue, ingestion and natural-language search."""

import logging
import re
from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.core.errors import ForbiddenError, NotFoundError
from app.jobs.csv_import import parse_csv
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
)
from app.utils.levels import detect_employment_type, detect_level
from app.utils.places import find_place, place_in_query
from app.utils.skills import CATEGORY_OF, extract_skills, normalize_skill, normalize_skills
from app.utils.text import tokenize

logger = logging.getLogger(__name__)

DEMO_JOBS_PATH = BACKEND_DIR / "data" / "demo_jobs.csv"
DEMO_SOURCE = "Synthetic demo data"

# Share of the search relevance that comes from skills named in the query.
_SKILL_SHARE = 0.4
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
    is_demo: bool = False,
    errors: list[RowError] | None = None,
) -> tuple[IngestResponse, list[Job]]:
    """Store new jobs, skip duplicates and update the search indexes."""
    known = job_repository.existing_hashes(db, owner_id)
    created: list[Job] = []
    for record in records:
        job = build_job(record, source=source, owner_id=owner_id, is_demo=is_demo)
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


def seed_demo_jobs(db: Session, retriever: JobRetriever) -> int:
    """Load the synthetic demo jobs once. They are always kept apart from real jobs."""
    if job_repository.has_demo_jobs(db):
        return 0
    parsed = parse_csv(DEMO_JOBS_PATH.read_bytes())
    response, _ = ingest(
        db, retriever, parsed.jobs, source=DEMO_SOURCE, owner_id=None, is_demo=True
    )
    logger.info("Seeded %d synthetic demo jobs", response.created)
    return response.created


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


def _constraints(
    explicit: JobFilters, understood: QueryInterpretation
) -> Iterator[tuple[JobFilters, str | None]]:
    """The filters to try in turn, from exact to loose, with a note for the user."""
    inferred = explicit.model_copy(
        update={
            "experience_level": explicit.experience_level or understood.experience_level,
            "employment_type": explicit.employment_type or understood.employment_type,
            "location": explicit.location or understood.location or "",
            "remote_only": explicit.remote_only or understood.remote,
        }
    )
    yield inferred, None
    place = find_place(understood.location or "")
    wider = inferred
    if place and place.is_city and not explicit.location:
        country = next(iter(place.countries))
        wider = inferred.model_copy(update={"location": country})
        yield wider, f"No match in {place.name}, so this shows jobs open to {country}."
    unlevelled = wider.model_copy(
        update={
            "experience_level": explicit.experience_level,
            "employment_type": explicit.employment_type,
        }
    )
    if unlevelled != wider:
        yield unlevelled, "No job states this level and type, so both were ignored."
    if unlevelled != explicit:
        yield explicit, "No job meets all of this, so level, type and location were ignored."


def search(
    db: Session, retriever: JobRetriever, request: JobSearchRequest, user_id: int | None
) -> tuple[list[JobSearchHit], int, QueryInterpretation]:
    retriever.sync(db, wait=False)
    explicit = request.filters
    locations = job_repository.distinct_values(db, user_id, explicit.demo)["locations"]
    understood = interpret_query(request.query, locations)

    allowed: dict[int, str] = {}
    for filters, note in _constraints(explicit, understood):
        allowed = retriever.indexed(job_repository.visible_hashes(db, user_id, filters))
        if allowed:
            understood.relaxation = note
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
        hits.append(
            JobSearchHit(
                job=JobSummary.model_validate(job),
                relevance=round(relevance * 100, 1),
                matched_query_skills=matched,
                match_score=None,
            )
        )
    hits.sort(key=lambda hit: (-hit.relevance, hit.job.id))
    if request.sort == "newest":
        hits.sort(
            key=lambda hit: hit.job.source_published_at or hit.job.first_seen_at, reverse=True
        )
    elif request.sort != "relevance":
        hits.sort(key=lambda hit: getattr(hit.job, request.sort).lower())
    start = (request.page - 1) * request.page_size
    return hits[start : start + request.page_size], len(hits), understood
