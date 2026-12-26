from collections.abc import Collection
from datetime import timedelta
from typing import Any

from sqlalchemy import ColumnElement, ScalarResult, func, literal, or_, select
from sqlalchemy.orm import Session, defer

from app.jobs.freshness import currently_open
from app.models import Job, JobSource, utcnow
from app.schemas.jobs import JobFilters, JobSort
from app.utils.places import WORLDWIDE, Place, country_name, find_place


def visible_to(user_id: int | None) -> ColumnElement[bool]:
    """Shared catalogue jobs, plus the jobs this user imported."""
    if user_id is None:
        return Job.owner_id.is_(None)
    return or_(Job.owner_id.is_(None), Job.owner_id == user_id)


def in_catalogue(*, demo: bool = False) -> ColumnElement[bool]:
    """Open jobs. Real and demo jobs are never mixed."""
    return Job.is_demo.is_(demo) & currently_open(utcnow())


def _open_in(country: str) -> ColumnElement[bool]:
    # Delimiters keep "Niger" from matching "Nigeria".
    return (literal(", ") + Job.country + literal(", ")).contains(f", {country}, ", autoescape=True)


def place_condition(place: Place) -> ColumnElement[bool]:
    """Jobs in a city, or open to candidates in a country or region."""
    if place.is_city:
        return or_(*(Job.location.icontains(name, autoescape=True) for name in place.city_names))
    return or_(
        *(_open_in(country) for country in sorted(place.countries)),
        Job.location.icontains(place.name, autoescape=True),
        Job.location == WORLDWIDE,
    )


def filter_conditions(filters: JobFilters) -> list[ColumnElement[bool]]:
    """Conditions for the given filters, including the choice of real or demo jobs."""
    conditions: list[ColumnElement[bool]] = [in_catalogue(demo=filters.demo)]
    if filters.title:
        conditions.append(Job.title.icontains(filters.title, autoescape=True))
    if filters.company:
        conditions.append(Job.company.icontains(filters.company, autoescape=True))
    if filters.location:
        place = find_place(filters.location)
        conditions.append(
            place_condition(place)
            if place
            else Job.location.icontains(filters.location, autoescape=True)
        )
    if filters.country:
        conditions.append(_open_in(country_name(filters.country) or filters.country))
    if filters.category:
        conditions.append(Job.category == filters.category)
    if filters.experience_level:
        conditions.append(Job.experience_level == filters.experience_level)
    if filters.employment_type:
        conditions.append(Job.employment_type == filters.employment_type)
    if filters.remote_only:
        conditions.append(Job.remote_status == "remote")
    if filters.remote_status:
        conditions.append(Job.remote_status == filters.remote_status)
    if filters.source:
        listed = select(JobSource.job_id).where(
            JobSource.source_name == filters.source, JobSource.is_active.is_(True)
        )
        conditions.append(or_(Job.source_name == filters.source, Job.id.in_(listed)))
    if filters.posted_within_days:
        since = utcnow() - timedelta(days=filters.posted_within_days)
        conditions.append(Job.source_published_at >= since)
    return conditions


def order_by(sort: JobSort) -> list[Any]:
    if sort == "title":
        return [func.lower(Job.title), Job.id]
    if sort == "company":
        return [func.lower(Job.company), Job.id]
    # Without a stated date, the day of discovery is the best known upper bound.
    return [func.coalesce(Job.source_published_at, Job.first_seen_at).desc(), Job.id.desc()]


def get_visible(db: Session, job_id: int, user_id: int | None) -> Job | None:
    """Any visible job, also a closed one, so that saved links explain themselves."""
    return db.scalar(select(Job).where(Job.id == job_id, visible_to(user_id)))


def visible_hashes(db: Session, user_id: int | None, filters: JobFilters) -> dict[int, str]:
    query = select(Job.id, Job.content_hash).where(visible_to(user_id), *filter_conditions(filters))
    return {row.id: row.content_hash for row in db.execute(query)}


def list_page(
    db: Session, user_id: int | None, filters: JobFilters, sort: JobSort, page: int, page_size: int
) -> tuple[list[Job], int]:
    conditions = [visible_to(user_id), *filter_conditions(filters)]
    total = db.scalar(select(func.count()).select_from(Job).where(*conditions)) or 0
    jobs = db.scalars(
        select(Job)
        .where(*conditions)
        .options(defer(Job.description))
        .order_by(*order_by(sort))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(jobs), total


def get_many(
    db: Session, job_ids: Collection[int], *, with_description: bool = True
) -> dict[int, Job]:
    if not job_ids:
        return {}
    query = select(Job).where(Job.id.in_(job_ids))
    if not with_description:
        query = query.options(defer(Job.description))
    return {job.id: job for job in db.scalars(query)}


def distinct_values(db: Session, user_id: int | None, demo: bool) -> dict[str, list[str]]:
    """Values for the filter menus."""
    conditions = (visible_to(user_id), in_catalogue(demo=demo))

    def values(column: Any) -> list[str]:
        found: ScalarResult[str] = db.scalars(
            select(column).where(*conditions, column.is_not(None)).distinct()
        )
        return sorted(found, key=str.lower)

    countries = {name for text in values(Job.country) for name in text.split(", ")}
    return {
        "categories": values(Job.category),
        "locations": values(Job.location),
        "countries": sorted(countries),
        "sources": values(Job.source_name),
    }


def existing_hashes(db: Session, owner_id: int | None) -> set[str]:
    """Hashes a new job would duplicate, from the viewpoint of its owner."""
    condition = Job.owner_id.is_(None) if owner_id is None else visible_to(owner_id)
    return set(db.scalars(select(Job.content_hash).where(condition)))


def has_demo_jobs(db: Session) -> bool:
    return db.scalar(select(Job.id).where(Job.is_demo.is_(True)).limit(1)) is not None
