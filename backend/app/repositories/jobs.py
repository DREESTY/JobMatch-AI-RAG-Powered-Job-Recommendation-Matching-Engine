from collections.abc import Collection
from datetime import timedelta
from typing import Any

from sqlalchemy import ColumnElement, ScalarResult, and_, case, func, literal, or_, select
from sqlalchemy.orm import Session, defer, load_only

from app.jobs.freshness import currently_open
from app.models import Job, JobSource, utcnow
from app.schemas.jobs import JobFilters, JobSort, SearchFilters
from app.utils.levels import EARLY_CAREER, EARLY_CAREER_YEARS
from app.utils.places import WORLDWIDE, Place, country_name, find_place


def visible_to(user_id: int | None) -> ColumnElement[bool]:
    """Shared catalogue jobs, plus the jobs this user imported."""
    if user_id is None:
        return Job.owner_id.is_(None)
    return or_(Job.owner_id.is_(None), Job.owner_id == user_id)


def in_catalogue() -> ColumnElement[bool]:
    return currently_open(utcnow())


def _listed(column: Any, name: str) -> ColumnElement[bool]:
    """A name in a ", " separated column. Delimiters keep "Niger" from matching "Nigeria"."""
    return (literal(", ") + column + literal(", ")).contains(f", {name}, ", autoescape=True)


def _open_in(country: str) -> ColumnElement[bool]:
    return _listed(Job.country, country)


IN_INDIA = Job.india_eligible.is_(True) & or_(
    Job.remote_status.is_(None), Job.remote_status != "remote"
)
REMOTE_FOR_INDIA = Job.india_eligible.is_(True) & (Job.remote_status == "remote")
DIRECT = Job.source_type.in_(("DIRECT_EMPLOYER", "ATS_EMPLOYER"))
# Some employers file jobs under "entry level" that ask for several years.
EARLY = and_(
    or_(Job.experience_level.in_(EARLY_CAREER), Job.is_graduate_program.is_(True)),
    func.coalesce(Job.min_years, 0) <= EARLY_CAREER_YEARS,
)


def place_condition(place: Place) -> ColumnElement[bool]:
    """Jobs in a city, or open to candidates in a country or region."""
    if place.is_city:
        return or_(*(Job.location.icontains(name, autoescape=True) for name in place.city_names))
    if place.name == "India":
        return Job.india_eligible.is_(True)
    return or_(
        *(_open_in(country) for country in sorted(place.countries)),
        Job.location.icontains(place.name, autoescape=True),
        Job.location == WORLDWIDE,
    )


def filter_conditions(filters: JobFilters) -> list[ColumnElement[bool]]:
    """Conditions for open jobs that meet the filters."""
    conditions: list[ColumnElement[bool]] = [in_catalogue()]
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
    if isinstance(filters, SearchFilters) and filters.levels:
        conditions.append(
            or_(Job.experience_level.in_(filters.levels), Job.is_graduate_program.is_(True))
            if "entry" in filters.levels
            else Job.experience_level.in_(filters.levels)
        )
    if filters.early_career:
        conditions.append(EARLY)
    if filters.graduate_program:
        conditions.append(Job.is_graduate_program.is_(True))
    if filters.market == "india":
        conditions.append(Job.india_eligible.is_(True))
    elif filters.market == "in_india":
        conditions.append(IN_INDIA)
    elif filters.market == "remote_india":
        conditions.append(REMOTE_FOR_INDIA)
    if filters.city:
        conditions.append(_listed(Job.cities, filters.city))
    if filters.state:
        conditions.append(_listed(Job.states, filters.state))
    if filters.remote_scope:
        conditions.append(Job.remote_scope == filters.remote_scope)
    if filters.source_type == "direct":
        conditions.append(DIRECT)
    elif filters.source_type == "aggregator":
        conditions.append(Job.source_type == "JOB_AGGREGATOR")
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
    if sort in {"priority", "relevance"}:
        return [
            # In India, remote for India, unknown, abroad.
            case((IN_INDIA, 0), (REMOTE_FOR_INDIA, 1), (Job.india_eligible.is_(None), 2), else_=3),
            case(
                (EARLY, 0),
                (Job.experience_level.is_(None), 1),
                (Job.experience_level == "mid", 2),
                else_=3,
            ),
            case((DIRECT, 0), else_=1),
            *order_by("newest"),
        ]
    # Without a stated date, the day of discovery is the best known upper bound.
    return [func.coalesce(Job.source_published_at, Job.first_seen_at).desc(), Job.id.desc()]


def get_visible(db: Session, job_id: int, user_id: int | None) -> Job | None:
    """Any visible job, also a closed one, so that saved links explain themselves."""
    return db.scalar(select(Job).where(Job.id == job_id, visible_to(user_id)))


def visible_hashes(db: Session, user_id: int | None, filters: JobFilters) -> dict[int, str]:
    query = select(Job.id, Job.content_hash).where(visible_to(user_id), *filter_conditions(filters))
    return {row.id: row.content_hash for row in db.execute(query)}


def visible_titles(db: Session, user_id: int | None, filters: JobFilters) -> dict[int, str]:
    query = select(Job.id, Job.title).where(visible_to(user_id), *filter_conditions(filters))
    return {row.id: row.title for row in db.execute(query)}


def visible_facts(db: Session, user_id: int) -> list[Job]:
    """Open jobs with only the columns that decide whether they can be recommended."""
    query = (
        select(Job)
        .where(visible_to(user_id), in_catalogue())
        .options(
            load_only(
                Job.owner_id, Job.content_hash, Job.location, Job.country, Job.remote_status,
                Job.remote_scope, Job.india_eligible, Job.experience_level, Job.employment_type,
                Job.is_graduate_program, Job.min_years,
            )
        )
    )  # fmt: skip
    return list(db.scalars(query))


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


def distinct_values(db: Session, user_id: int | None) -> dict[str, list[str]]:
    """Values for the filter menus."""
    conditions = (visible_to(user_id), in_catalogue())

    def values(column: Any) -> list[str]:
        found: ScalarResult[str] = db.scalars(
            select(column).where(*conditions, column.is_not(None)).distinct()
        )
        return sorted(found, key=str.lower)

    def names(column: Any) -> list[str]:
        return sorted({name for text in values(column) for name in text.split(", ")})

    return {
        "categories": values(Job.category),
        "locations": values(Job.location),
        "countries": names(Job.country),
        "cities": names(Job.cities),
        "states": names(Job.states),
        "sources": values(Job.source_name),
    }


def existing_hashes(db: Session, owner_id: int | None) -> set[str]:
    """Hashes a new job would duplicate, from the viewpoint of its owner."""
    condition = Job.owner_id.is_(None) if owner_id is None else visible_to(owner_id)
    return set(db.scalars(select(Job.content_hash).where(condition)))
