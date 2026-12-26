"""Decide which providers are due.

All state is in the database. The schedule therefore survives restarts and does not
depend on which process asks: the worker, a cron job or an external scheduler.
"""

import logging
from datetime import datetime, timedelta

from app.core.config import Settings
from app.jobs.ingestion import (
    LEASE,
    SessionFactory,
    SyncOptions,
    provider_state,
    synchronise,
)
from app.jobs.providers import all_providers
from app.jobs.providers.base import JobProvider
from app.models import ProviderState, SyncRun, utcnow

logger = logging.getLogger(__name__)

_FIRST_RETRY = timedelta(minutes=15)


def next_due(provider: JobProvider, state: ProviderState) -> datetime | None:
    """When to synchronise next. None means immediately, because it never ran."""
    if state.last_attempt_at is None:
        return None
    interval = provider.info.sync_interval
    if state.consecutive_failures:
        retry = _FIRST_RETRY * 2 ** min(state.consecutive_failures - 1, 10)
        interval = min(retry, interval)
    return state.last_attempt_at + interval


def is_running(state: ProviderState, now: datetime) -> bool:
    return state.locked_at is not None and state.locked_at > now - LEASE


def is_due(provider: JobProvider, state: ProviderState, now: datetime) -> bool:
    if not provider.configured or not state.enabled or is_running(state, now):
        return False
    due = next_due(provider, state)
    return due is None or due <= now


def run_due(
    session_factory: SessionFactory, settings: Settings, options: SyncOptions | None = None
) -> list[SyncRun]:
    """Synchronise every due provider, one after the other."""
    runs = []
    for key, provider in all_providers(settings).items():
        try:
            with session_factory() as db:
                due = is_due(provider, provider_state(db, key), utcnow())
            if due:
                run = synchronise(session_factory, settings, provider, "schedule", None, options)
                if run is not None:
                    runs.append(run)
        except Exception as exc:  # one provider must not stop the others
            logger.error("%s: could not be synchronised (%s)", key, type(exc).__name__)
    return runs


def run_selected(
    session_factory: SessionFactory,
    settings: Settings,
    keys: list[str],
    options: SyncOptions | None = None,
) -> list[SyncRun]:
    """Synchronise the given providers now, whether they are due or not."""
    runs = []
    for key in keys:
        provider = all_providers(settings)[key]
        try:
            run = synchronise(session_factory, settings, provider, "manual", None, options)
        except Exception as exc:
            logger.error("%s: could not be synchronised (%s)", key, type(exc).__name__)
            continue
        if run is not None:
            runs.append(run)
    return runs
