"""Decide which jobs are still open.

A job is hidden only for a stated reason:

``expired``  the expiry date of the source has passed
``closed``   the source confirmed that it is closed, or a complete feed no longer has it
``stale``    no source confirmed it for JOB_STALE_DAYS, although the source was reachable

A failed synchronisation proves nothing, so it never hides a job.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.jobs.providers.base import JobProvider, ProviderClient, ProviderError
from app.models import Job, JobSource, is_employer_source

logger = logging.getLogger(__name__)

CHECK_AFTER = timedelta(hours=20)
CHECK_LIMIT = 40
_CHECK_BATCH = 20
# A complete feed that lost more than this share at once is more likely to be broken.
_MAX_PLAUSIBLE_LOSS = 0.8
_LOSS_CHECK_FROM = 20


def close_missing(
    db: Session, provider: JobProvider, run_started: datetime, seen: int, board: str | None = None
) -> int:
    """Close listings absent from a complete feed, or from a complete board of an employer.

    Call only after everything was read. An employer may have closed its last vacancy, so
    an empty board counts, while an empty feed of an aggregator does not.
    """
    if board is None and (not provider.info.complete_feed or seen == 0):
        return 0
    condition = [JobSource.provider == provider.info.key, JobSource.is_active.is_(True)]
    if board is not None:
        condition.append(JobSource.board == board)
    open_count = db.scalar(select(func.count()).select_from(JobSource).where(*condition)) or 0
    missing = list(
        db.scalars(select(JobSource).where(*condition, JobSource.last_seen_at < run_started))
    )
    if open_count >= _LOSS_CHECK_FROM and len(missing) > open_count * _MAX_PLAUSIBLE_LOSS:
        logger.warning(
            "%s: %d of %d listings disappeared at once; none was closed",
            provider.info.key,
            len(missing),
            open_count,
        )
        return 0
    return _deactivate(db, missing, "closed", run_started)


def verify_unseen(db: Session, provider: JobProvider, client: ProviderClient, now: datetime) -> int:
    """Ask the provider about listings that have left its feed. Returns the closures."""
    unseen = list(
        db.scalars(
            select(JobSource)
            .where(
                JobSource.provider == provider.info.key,
                JobSource.is_active.is_(True),
                JobSource.last_checked_at < now - CHECK_AFTER,
            )
            .order_by(JobSource.last_checked_at)
            .limit(CHECK_LIMIT)
        )
    )
    closed: list[JobSource] = []
    for start in range(0, len(unseen), _CHECK_BATCH):
        batch = unseen[start : start + _CHECK_BATCH]
        try:
            states = provider.check(client, [source.external_id for source in batch])
        except ProviderError as exc:
            logger.warning("%s: status check failed (%s)", provider.info.key, exc.kind)
            break
        if not states:
            break
        for source in batch:
            source.last_checked_at = now
            state = states.get(source.external_id, "unknown")
            if state == "active":
                source.last_verified_at = now
                source.job.last_verified_at = now
            elif state == "closed":
                closed.append(source)
    return _deactivate(db, closed, "closed", now)


def expire(db: Session, now: datetime) -> int:
    """Hide jobs whose stated expiry date has passed."""
    expired = db.scalars(
        select(JobSource).where(JobSource.is_active.is_(True), JobSource.expires_at <= now)
    )
    return _deactivate(db, list(expired), "expired", now)


def hide_stale(db: Session, provider_key: str, now: datetime, stale_days: int) -> int:
    """Hide unconfirmed listings. Call only after the provider answered successfully."""
    stale = db.scalars(
        select(JobSource).where(
            JobSource.provider == provider_key,
            JobSource.is_active.is_(True),
            JobSource.last_verified_at < now - timedelta(days=stale_days),
        )
    )
    return _deactivate(db, list(stale), "stale", now)


def purge(db: Session, now: datetime, retention_days: int) -> int:
    """Delete provider jobs that have been hidden for a long time."""
    result = db.execute(
        delete(Job).where(
            Job.is_active.is_(False),
            Job.inactive_since < now - timedelta(days=retention_days),
            Job.owner_id.is_(None),
            # Jobs from a CSV import have no source that could close them.
            Job.source_type.is_not(None),
        )
    )
    return int(result.rowcount)  # type: ignore[attr-defined]


def currently_open(now: datetime):  # type: ignore[no-untyped-def]
    """SQL condition for jobs that may be shown. Also covers the time between two runs."""
    return Job.is_active.is_(True) & or_(Job.expires_at.is_(None), Job.expires_at > now)


def _deactivate(db: Session, sources: list[JobSource], reason: str, now: datetime) -> int:
    """Close listings, and hide jobs without another open listing."""
    if not sources:
        return 0
    db.execute(
        update(JobSource)
        .where(JobSource.id.in_([source.id for source in sources]))
        .values(is_active=False, inactive_reason=reason)
    )
    db.flush()
    hidden = 0
    job_ids = {source.job_id for source in sources}
    jobs = db.scalars(
        select(Job)
        .where(Job.id.in_(job_ids))
        .options(selectinload(Job.sources))
        .execution_options(populate_existing=True)
    )
    for job in jobs:
        remaining = best_listing(job)
        if remaining is not None and not closed_by_employer(job):
            use_as_primary(job, remaining)
        elif job.is_active:
            job.is_active = False
            job.inactive_reason = reason
            job.inactive_since = now
            hidden += 1
    db.flush()
    return hidden


def best_listing(job: Job) -> JobSource | None:
    """The open listing to show: the employer's own one before any aggregator."""
    usable = [source for source in job.sources if source.is_active]
    return min(usable, key=lambda s: (not is_employer_source(s.source_type), s.id), default=None)


def closed_by_employer(job: Job) -> bool:
    """The employer took the vacancy down. Copies elsewhere are out of date."""
    own = [source for source in job.sources if is_employer_source(source.source_type)]
    return any(s.inactive_reason == "closed" for s in own) and not any(s.is_active for s in own)


def use_as_primary(job: Job, source: JobSource) -> None:
    """Point a job to one of its listings, for example after the first one closed."""
    job.source_name = source.source_name
    job.source_type = source.source_type
    job.ats_provider = source.provider if source.board else None
    job.employer_careers_url = source.careers_url or job.employer_careers_url
    job.external_job_id = source.external_id
    job.source_url = source.source_url
    job.original_application_url = source.application_url
    job.source_published_at = source.published_at
    job.source_date_is_update = source.date_is_update
    job.expires_at = source.expires_at
