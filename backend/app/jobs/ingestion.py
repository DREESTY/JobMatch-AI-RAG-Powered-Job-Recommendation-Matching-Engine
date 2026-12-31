"""Synchronise the shared catalogue with one provider."""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import Settings
from app.jobs import directory, freshness
from app.jobs.deduplication import canonical_url, dedupe_key, find_same_vacancy
from app.jobs.normalization import job_fields, payload_hash
from app.jobs.providers.ats import AtsProvider
from app.jobs.providers.base import JobProvider, Page, ProviderClient, ProviderError
from app.jobs.schemas import ProviderJob, ProviderQuery, Trigger
from app.models import (
    CompanyBoard,
    Job,
    JobSource,
    ProviderState,
    SyncRun,
    is_employer_source,
    utcnow,
)

logger = logging.getLogger(__name__)

# A run that has held its lease for longer was killed.
LEASE = timedelta(minutes=30)
# Short transactions, because SQLite allows only one writer at a time.
_COMMIT_EVERY = 20

SessionFactory = Callable[[], Session]


@dataclass(frozen=True)
class SyncOptions:
    """Replaceable parts of the HTTP client, for tests."""

    transport: httpx.BaseTransport | None = None
    sleep: Callable[[float], None] | None = None


def provider_state(db: Session, key: str) -> ProviderState:
    state = db.get(ProviderState, key)
    if state is None:
        state = ProviderState(provider=key, enabled=True, consecutive_failures=0)
        db.add(state)
        try:
            db.commit()
        except IntegrityError:  # another process was faster
            db.rollback()
            state = db.get_one(ProviderState, key)
    return state


def requests_today(db: Session, key: str, now: datetime) -> int:
    used = db.scalar(
        select(func.sum(SyncRun.requests)).where(
            SyncRun.provider == key, SyncRun.started_at > now - timedelta(days=1)
        )
    )
    return used or 0


def _acquire(db: Session, key: str, now: datetime) -> bool:
    """Take the lease of a provider. Atomic, so it also works between processes."""
    result = db.execute(
        update(ProviderState)
        .where(
            ProviderState.provider == key,
            or_(ProviderState.locked_at.is_(None), ProviderState.locked_at < now - LEASE),
        )
        .values(locked_at=now)
    )
    db.commit()
    return bool(result.rowcount)  # type: ignore[attr-defined]


def synchronise(
    session_factory: SessionFactory,
    settings: Settings,
    provider: JobProvider,
    trigger: Trigger,
    query: ProviderQuery | None = None,
    options: SyncOptions | None = None,
) -> SyncRun | None:
    """Fetch, normalise and store the listings of one provider.

    Listings are committed in small groups, so a failure keeps what was already read.
    Returns None if the provider is busy, not usable or out of its daily budget.
    """
    key = provider.info.key
    options = options or SyncOptions()
    started = utcnow()
    with session_factory() as db:
        state = provider_state(db, key)
        if not provider.configured or not state.enabled:
            return None
        budget = provider.info.daily_requests
        if budget is not None and requests_today(db, key, started) >= budget:
            logger.info("%s: the daily request budget is used up", key)
            return None
        if isinstance(provider, AtsProvider) and not directory.prepare(db, provider):
            return None  # no employer in the directory uses this system
        if not _acquire(db, key, started):
            return None
        # A killed run cannot have finished its log entry.
        db.execute(
            update(SyncRun)
            .where(SyncRun.provider == key, SyncRun.status == "running")
            .values(status="failed", error_kind="interrupted", error="The run was interrupted.")
        )
        run = SyncRun(
            provider=key,
            trigger=trigger,
            query=query.label() if query else None,
            status="running",
            started_at=started,
        )
        db.add(run)
        db.commit()
        try:
            _run(db, settings, provider, run, query, options)
        except Exception as exc:
            db.rollback()
            logger.error("%s: synchronisation failed (%s)", key, type(exc).__name__, exc_info=True)
            run.status = "failed"
            run.error_kind = "internal"
            run.error = "Internal error. See the server log."
        finally:
            _finish(db, run, trigger)
        db.expunge(run)
        return run


def _run(
    db: Session,
    settings: Settings,
    provider: JobProvider,
    run: SyncRun,
    query: ProviderQuery | None,
    options: SyncOptions,
) -> None:
    client = ProviderClient(
        settings,
        provider.info.request_interval if query is None else 0.3,
        options.transport,
        **({"sleep": options.sleep} if options.sleep else {}),
        # Somebody waits for a live search, so it does not retry for long.
        max_retries=None if query is None else 1,
    )
    with client:
        pages = provider.fetch(client) if query is None else provider.search(client, query)
        seen: set[str] = set()
        boards = failed_boards = 0
        try:
            for page in _within_budget(db, provider, client, pages):
                run.invalid += page.invalid
                for number, listing in enumerate(page.jobs, start=1):
                    # Overlapping pages and searches repeat listings.
                    if listing.external_id in seen:
                        continue
                    seen.add(listing.external_id)
                    _store(db, provider, listing, run)
                    if number % _COMMIT_EVERY == 0:
                        db.commit()
                _confirm(db, provider, page.still_open, run)
                if page.board is not None:
                    boards += 1
                    failed_boards += page.board_error is not None
                    _finish_board(db, provider, page, run)
                run.requests = client.requests
                db.commit()
            run.status = "success"
            if failed_boards:
                run.status = "failed" if failed_boards == boards else "partial"
                run.error_kind = "boards"
                run.error = f"{failed_boards} of {boards} company boards could not be read."
        except ProviderError as exc:
            db.rollback()
            run.status = "partial" if run.fetched else "failed"
            run.error_kind, run.error = exc.kind, str(exc)
            logger.warning("%s: %s after %d listings", provider.info.key, exc.kind, run.fetched)

        if query is None:
            now = utcnow()
            if run.status == "success" and run.invalid == 0:
                # An unreadable listing may be one that is still open.
                run.deactivated += freshness.close_missing(
                    db, provider, run.started_at, run.fetched
                )
            if run.status == "success" and run.fetched:
                run.deactivated += freshness.verify_unseen(db, provider, client, now)
                run.deactivated += freshness.hide_stale(
                    db, provider.info.key, now, settings.job_stale_days
                )
            run.deactivated += freshness.expire(db, now)
            freshness.purge(db, now, settings.job_retention_days)
        run.requests = client.requests
        db.commit()


def _confirm(db: Session, provider: JobProvider, external_ids: list[str], run: SyncRun) -> None:
    """Listings that are still published and whose text is already stored."""
    now = utcnow()
    for start in range(0, len(external_ids), 200):
        sources = db.scalars(
            select(JobSource)
            .where(
                JobSource.provider == provider.info.key,
                JobSource.external_id.in_(external_ids[start : start + 200]),
            )
            .options(selectinload(JobSource.job).defer(Job.description))
        )
        for source in sources:
            source.last_seen_at = source.last_verified_at = source.last_checked_at = now
            source.job.last_seen_at = source.job.last_verified_at = now
            run.fetched += 1
            run.unchanged += 1


def _finish_board(db: Session, provider: JobProvider, page: Page, run: SyncRun) -> None:
    """Record the result of one employer board and close the vacancies it no longer has."""
    assert page.board is not None
    db.flush()
    if page.board_complete and page.invalid == 0:
        run.deactivated += freshness.close_missing(
            db, provider, run.started_at, len(page.jobs), page.board
        )
    board = db.scalar(
        select(CompanyBoard).where(
            CompanyBoard.ats == provider.info.key, CompanyBoard.identifier == page.board
        )
    )
    if board is None:
        return
    now = utcnow()
    board.last_checked_at = now
    if page.board_error is not None:
        board.status = "not_found" if page.board_error.kind == "not_found" else "failing"
        board.error = str(page.board_error)
        return
    board.status, board.error, board.verified_at = "active", None, now
    board.published_jobs = page.published
    board.relevant_jobs = len(page.jobs) + len(
        set(page.still_open) - {listing.external_id for listing in page.jobs}
    )


def _within_budget(
    db: Session, provider: JobProvider, client: ProviderClient, pages: Iterator[Page]
) -> Iterator[Page]:
    budget = provider.info.daily_requests
    used = requests_today(db, provider.info.key, utcnow()) if budget is not None else 0
    for page in pages:
        yield page
        if budget is not None and used + client.requests >= budget:
            break


def _finish(db: Session, run: SyncRun, trigger: Trigger) -> None:
    now = utcnow()
    run.finished_at = now
    state = db.get_one(ProviderState, run.provider)
    state.locked_at = None
    if trigger != "search":  # a live search does not replace the regular synchronisation
        state.last_attempt_at = now
        if run.status == "failed":
            state.consecutive_failures += 1
        else:
            state.last_success_at = now
            state.consecutive_failures = 0
    db.commit()
    logger.info(
        "%s: %s, %d fetched, %d new, %d updated, %d duplicates, %d invalid, %d hidden",
        run.provider, run.status, run.fetched, run.created, run.updated, run.duplicates,
        run.invalid, run.deactivated,
    )  # fmt: skip


def _store(db: Session, provider: JobProvider, listing: ProviderJob, run: SyncRun) -> None:
    now = utcnow()
    if listing.expires_at is not None and listing.expires_at <= now:
        return  # already over; a known listing is closed by the expiry check
    run.fetched += 1
    digest = payload_hash(listing)
    source = db.scalar(
        select(JobSource)
        .where(
            JobSource.provider == provider.info.key,
            JobSource.external_id == listing.external_id,
        )
        # Most listings are known and unchanged, so the long text would be read for nothing.
        .options(joinedload(JobSource.job).defer(Job.description))
    )
    if source is None:
        _add(db, provider, listing, digest, run, now)
        return

    job = source.job
    was_active, is_primary = source.is_active, job.external_job_id == source.external_id
    source.last_seen_at = source.last_verified_at = source.last_checked_at = now
    source.is_active, source.inactive_reason = True, None
    job.last_seen_at = job.last_verified_at = now
    changed = source.payload_hash != digest
    if changed:
        _copy_listing(source, listing, digest)
    if not job.is_active and not (
        freshness.closed_by_employer(job) and not is_employer_source(listing.source_type)
    ):
        job.is_active, job.inactive_reason, job.inactive_since = True, None, None
        is_primary = is_primary or freshness.best_listing(job) is source
    if is_primary and (changed or not was_active):
        _apply(job, job_fields(listing, provider.info.name))
    if changed or not was_active:
        run.updated += 1
    else:
        run.unchanged += 1


def _add(
    db: Session,
    provider: JobProvider,
    listing: ProviderJob,
    digest: str,
    run: SyncRun,
    now: datetime,
) -> None:
    fields = job_fields(listing, provider.info.name)
    canonical = canonical_url(listing.application_url)
    key = dedupe_key(fields["company"], fields["title"])
    job = find_same_vacancy(db, provider.info.key, canonical, key, fields)
    source = JobSource(
        provider=provider.info.key,
        external_id=listing.external_id,
        source_name=provider.info.name,
        first_seen_at=now,
        last_seen_at=now,
        last_verified_at=now,
        last_checked_at=now,
        is_active=True,
    )
    _copy_listing(source, listing, digest)
    if job is None:
        job = Job(first_seen_at=now, is_active=True)
        _apply(job, fields)
        db.add(job)
        run.created += 1
    else:
        run.duplicates += 1
        from_employer = is_employer_source(listing.source_type)
        if from_employer or not job.is_direct:
            # A closed job that reappears, a full text instead of an excerpt, and the
            # employer's own listing instead of a copy of it win.
            if (
                not job.is_active
                or (from_employer and not job.is_direct)
                or (job.description_is_excerpt and not listing.description_is_excerpt)
            ):
                _apply(job, fields)
            job.is_active, job.inactive_reason, job.inactive_since = True, None, None
    job.last_seen_at = job.last_verified_at = now
    job.sources.append(source)
    db.flush()


def _copy_listing(source: JobSource, listing: ProviderJob, digest: str) -> None:
    source.source_url = listing.source_url
    source.source_type = listing.source_type
    source.board = listing.board
    source.careers_url = listing.careers_url
    source.application_url = listing.application_url
    source.canonical_url = canonical_url(listing.application_url)
    source.published_at = listing.published_at
    source.date_is_update = listing.date_is_update
    source.expires_at = listing.expires_at
    source.payload_hash = digest


def _apply(job: Job, fields: dict[str, object]) -> None:
    for name, value in fields.items():
        setattr(job, name, value)
    job.dedupe_key = dedupe_key(job.company, job.title)
