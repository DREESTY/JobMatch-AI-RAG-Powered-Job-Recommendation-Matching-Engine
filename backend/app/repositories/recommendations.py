from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session, contains_eager

from app.models import Job, MatchExplanation, Recommendation, User
from app.repositories.jobs import filter_conditions, in_catalogue
from app.schemas.jobs import JobFilters


def _of_kind(user_id: int, demo: bool) -> tuple[ColumnElement[bool], ...]:
    jobs = select(Job.id).where(Job.is_demo.is_(demo))
    return (Recommendation.user_id == user_id, Recommendation.job_id.in_(jobs))


def replace_all(
    db: Session, user_id: int, demo: bool, recommendations: list[Recommendation]
) -> None:
    # Locking the user row keeps two simultaneous runs from interleaving.
    db.execute(select(User.id).where(User.id == user_id).with_for_update())
    db.execute(delete(Recommendation).where(*_of_kind(user_id, demo)))
    db.add_all(recommendations)


def list_all(
    db: Session, user_id: int, category: str = "", *, demo: bool = False
) -> list[Recommendation]:
    """Recommendations for open jobs with the job loaded, best first."""
    query = (
        select(Recommendation)
        .join(Recommendation.job)
        .options(contains_eager(Recommendation.job))
        .where(Recommendation.user_id == user_id, in_catalogue(demo=demo))
        .order_by(Recommendation.score.desc(), Recommendation.job_id)
    )
    if category:
        query = query.where(Job.category == category)
    return list(db.scalars(query))


def list_page(
    db: Session, user_id: int, filters: JobFilters, min_score: float, page: int, page_size: int
) -> tuple[list[Recommendation], int]:
    conditions = [
        Recommendation.user_id == user_id,
        Recommendation.score >= min_score,
        *filter_conditions(filters),
    ]
    total = db.scalar(
        select(func.count()).select_from(Recommendation).join(Recommendation.job).where(*conditions)
    )
    rows = db.scalars(
        select(Recommendation)
        .join(Recommendation.job)
        .options(contains_eager(Recommendation.job))
        .where(*conditions)
        .order_by(Recommendation.score.desc(), Recommendation.job_id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), total or 0


def latest(db: Session, user_id: int, *, demo: bool = False) -> Recommendation | None:
    """Any row of the most recent run; all rows of a run share date and fingerprint."""
    return db.scalar(select(Recommendation).where(*_of_kind(user_id, demo)).limit(1))


def get_explanation(db: Session, user_id: int, job_id: int) -> MatchExplanation | None:
    return db.scalar(
        select(MatchExplanation).where(
            MatchExplanation.user_id == user_id, MatchExplanation.job_id == job_id
        )
    )
