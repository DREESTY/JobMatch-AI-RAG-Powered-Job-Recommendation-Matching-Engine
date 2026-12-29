"""Queries about the shared catalogue of jobs and its synchronisation."""

from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.jobs.freshness import currently_open
from app.models import CompanyBoard, Job, JobSource, ProviderState, SyncRun


def _shared_and_open(now: datetime) -> list[ColumnElement[bool]]:
    return [Job.owner_id.is_(None), currently_open(now)]


def count_open(db: Session, now: datetime, *extra: ColumnElement[bool]) -> int:
    query = select(func.count()).select_from(Job).where(*_shared_and_open(now), *extra)
    return db.scalar(query) or 0


def count_new(db: Session, now: datetime, days: int) -> int:
    return count_open(db, now, Job.first_seen_at >= now - timedelta(days=days))


def count_by_category(db: Session, now: datetime) -> Counter[str]:
    query = select(Job.category, func.count()).where(*_shared_and_open(now)).group_by(Job.category)
    return Counter({row[0]: row[1] for row in db.execute(query)})


def count_by_country(db: Session, now: datetime) -> Counter[str]:
    query = (
        select(Job.country, Job.location, func.count())
        .where(*_shared_and_open(now))
        .group_by(Job.country, Job.location)
    )
    counts: Counter[str] = Counter()
    for country, location, count in db.execute(query):
        if country:
            counts["Several countries" if ", " in country else country] += count
        else:
            counts["Worldwide" if location == "Worldwide" else "Not stated"] += count
    return counts


def count_by_city(db: Session, now: datetime) -> Counter[str]:
    """Open jobs by Indian city. A job in two cities counts for both."""
    query = (
        select(Job.cities, func.count())
        .where(*_shared_and_open(now), Job.cities.is_not(None))
        .group_by(Job.cities)
    )
    counts: Counter[str] = Counter()
    for cities, count in db.execute(query):
        for city in (cities or "").split(", "):
            counts[city] += count
    return counts


def count_by_employment_type(db: Session, now: datetime) -> Counter[str]:
    query = (
        select(Job.employment_type, func.count())
        .where(*_shared_and_open(now))
        .group_by(Job.employment_type)
    )
    return Counter({row[0] or "not_stated": row[1] for row in db.execute(query)})


def list_boards(db: Session) -> list[CompanyBoard]:
    return list(db.scalars(select(CompanyBoard).order_by(func.lower(CompanyBoard.company))))


def count_by_provider(db: Session, now: datetime) -> dict[str, int]:
    """Open jobs by provider. A job found at two providers counts for both."""
    query = (
        select(JobSource.provider, func.count(func.distinct(JobSource.job_id)))
        .join(JobSource.job)
        .where(JobSource.is_active.is_(True), *_shared_and_open(now))
        .group_by(JobSource.provider)
    )
    return {row[0]: row[1] for row in db.execute(query)}


def count_inactive_by_provider(db: Session) -> dict[str, int]:
    query = (
        select(JobSource.provider, func.count())
        .where(JobSource.is_active.is_(False))
        .group_by(JobSource.provider)
    )
    return {row[0]: row[1] for row in db.execute(query)}


def provider_states(db: Session) -> dict[str, ProviderState]:
    return {state.provider: state for state in db.scalars(select(ProviderState))}


def last_runs(db: Session) -> dict[str, SyncRun]:
    """The latest regular run of each provider, without live searches."""
    latest = (
        select(func.max(SyncRun.id)).where(SyncRun.trigger != "search").group_by(SyncRun.provider)
    )
    runs = db.scalars(select(SyncRun).where(SyncRun.id.in_(latest)))
    return {run.provider: run for run in runs}


def list_runs(
    db: Session, provider: str, status: str, page: int, page_size: int
) -> tuple[list[SyncRun], int]:
    conditions = []
    if provider:
        conditions.append(SyncRun.provider == provider)
    if status:
        conditions.append(SyncRun.status == status)
    total = db.scalar(select(func.count()).select_from(SyncRun).where(*conditions)) or 0
    runs = db.scalars(
        select(SyncRun)
        .where(*conditions)
        .order_by(SyncRun.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(runs), total


def recently_searched(db: Session, provider: str, query: str, since: datetime) -> bool:
    found = db.scalar(
        select(SyncRun.id)
        .where(
            SyncRun.provider == provider,
            SyncRun.trigger == "search",
            SyncRun.query == query,
            SyncRun.status == "success",
            SyncRun.started_at > since,
        )
        .limit(1)
    )
    return found is not None
