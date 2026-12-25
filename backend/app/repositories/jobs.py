from collections.abc import Collection
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.models import Job
from app.schemas.jobs import JobFilters, JobSort


def visible_to(user_id: int) -> ColumnElement[bool]:
    """Shared catalogue jobs plus the jobs this user imported."""
    return or_(Job.owner_id.is_(None), Job.owner_id == user_id)


def filter_conditions(filters: JobFilters) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if filters.title:
        conditions.append(Job.title.icontains(filters.title, autoescape=True))
    if filters.company:
        conditions.append(Job.company.icontains(filters.company, autoescape=True))
    if filters.location:
        conditions.append(Job.location.icontains(filters.location, autoescape=True))
    if filters.category:
        conditions.append(Job.category == filters.category)
    if filters.experience_level:
        conditions.append(Job.experience_level == filters.experience_level)
    if filters.employment_type:
        conditions.append(Job.employment_type == filters.employment_type)
    if filters.remote_only:
        conditions.append(Job.is_remote.is_(True))
    return conditions


def order_by(sort: JobSort) -> list[Any]:
    primary = {
        "title": func.lower(Job.title),
        "company": func.lower(Job.company),
    }.get(sort, Job.created_at.desc())
    return [primary, Job.id]


def get_visible(db: Session, job_id: int, user_id: int) -> Job | None:
    return db.scalar(select(Job).where(Job.id == job_id, visible_to(user_id)))


def visible_hashes(db: Session, user_id: int, filters: JobFilters | None = None) -> dict[int, str]:
    query = select(Job.id, Job.content_hash).where(visible_to(user_id))
    if filters:
        query = query.where(*filter_conditions(filters))
    return {row.id: row.content_hash for row in db.execute(query)}


def list_page(
    db: Session, user_id: int, filters: JobFilters, sort: JobSort, page: int, page_size: int
) -> tuple[list[Job], int]:
    conditions = [visible_to(user_id), *filter_conditions(filters)]
    total = db.scalar(select(func.count()).select_from(Job).where(*conditions)) or 0
    jobs = db.scalars(
        select(Job)
        .where(*conditions)
        .order_by(*order_by(sort))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(jobs), total


def get_many(db: Session, job_ids: Collection[int]) -> dict[int, Job]:
    if not job_ids:
        return {}
    return {job.id: job for job in db.scalars(select(Job).where(Job.id.in_(job_ids)))}


def distinct_values(db: Session, user_id: int) -> tuple[list[str], list[str]]:
    categories = db.scalars(select(Job.category).where(visible_to(user_id)).distinct())
    locations = db.scalars(select(Job.location).where(visible_to(user_id)).distinct())
    return sorted(categories), sorted(locations)


def existing_hashes(db: Session, owner_id: int | None) -> set[str]:
    """Hashes a new job would duplicate, from the viewpoint of its owner."""
    condition = Job.owner_id.is_(None) if owner_id is None else visible_to(owner_id)
    return set(db.scalars(select(Job.content_hash).where(condition)))


def count_visible(db: Session, user_id: int) -> tuple[int, int]:
    """Number of visible jobs, and how many of them are synthetic."""
    rows = db.execute(
        select(Job.is_synthetic, func.count()).where(visible_to(user_id)).group_by(Job.is_synthetic)
    )
    counts = {bool(synthetic): count for synthetic, count in rows}
    return sum(counts.values()), counts.get(True, 0)


def has_shared_jobs(db: Session) -> bool:
    return db.scalar(select(Job.id).where(Job.owner_id.is_(None)).limit(1)) is not None
