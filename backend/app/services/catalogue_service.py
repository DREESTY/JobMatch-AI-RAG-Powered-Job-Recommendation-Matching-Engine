"""Provider overview, statistics and live search of the shared catalogue."""

import re
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ForbiddenError, NotFoundError
from app.jobs.ingestion import SessionFactory, SyncOptions, provider_state, synchronise
from app.jobs.providers import all_providers
from app.jobs.providers.base import JobProvider
from app.jobs.scheduler import is_due, is_running, next_due
from app.jobs.schemas import ProviderQuery
from app.models import Job, ProviderState, utcnow
from app.repositories import catalogue, jobs
from app.schemas.catalogue import (
    CatalogueStatistics,
    JobSourceInfo,
    LiveSearchResponse,
    LiveSearchSource,
    NamedCount,
    ProviderAdminInfo,
    ProviderStatus,
    SyncRunInfo,
    SyncStatus,
)
from app.utils.levels import detect_employment_type, detect_level
from app.utils.places import country_code, place_in_query
from app.utils.text import STOPWORDS

# Providers cache their own search results for hours, so asking again is pointless.
_SEARCH_AGAIN_AFTER = timedelta(hours=4)
_LEVEL_WORDS = re.compile(
    r"\b(intern(ship)?s?|entry[- ]level|junior|graduate|fresher|remote|work from home|wfh|"
    r"hybrid|part[- ]time|full[- ]time)\b",
    re.I,
)


def _status(provider: JobProvider, state: ProviderState | None) -> ProviderStatus:
    if not provider.configured:
        return "awaiting_configuration"
    if state is not None and not state.enabled:
        return "disabled"
    if state is not None and state.consecutive_failures:
        return "failing"
    if state is None or state.last_success_at is None:
        return "not_synchronised"
    return "operational"


def list_sources(db: Session, settings: Settings) -> list[JobSourceInfo]:
    states = catalogue.provider_states(db)
    active = catalogue.count_by_provider(db, utcnow())
    return [
        _source_info(provider, states.get(key), active.get(key, 0))
        for key, provider in all_providers(settings).items()
    ]


def _source_info(
    provider: JobProvider, state: ProviderState | None, active_jobs: int
) -> JobSourceInfo:
    info = provider.info
    return JobSourceInfo(
        key=info.key,
        name=info.name,
        homepage=info.homepage,
        coverage=info.coverage,
        source_type=info.source_type,
        status=_status(provider, state),
        supports_live_search=info.supports_search,
        active_jobs=active_jobs,
        last_success_at=state.last_success_at if state else None,
    )


def sync_status(db: Session, settings: Settings) -> SyncStatus:
    now = utcnow()
    sources = list_sources(db, settings)
    successes = [source.last_success_at for source in sources if source.last_success_at]
    return SyncStatus(
        running=any(is_running(state, now) for state in catalogue.provider_states(db).values()),
        last_success_at=max(successes, default=None),
        active_jobs=catalogue.count_open(db, now),
        sources=sources,
    )


def statistics(db: Session, settings: Settings) -> CatalogueStatistics:
    now = utcnow()
    names = {key: provider.info.name for key, provider in all_providers(settings).items()}
    by_source = catalogue.count_by_provider(db, now)
    states = catalogue.provider_states(db).values()
    return CatalogueStatistics(
        active_jobs=catalogue.count_open(db, now),
        new_last_24_hours=catalogue.count_new(db, now, 1),
        new_last_7_days=catalogue.count_new(db, now, 7),
        remote_jobs=catalogue.count_open(db, now, Job.remote_status == "remote"),
        in_india_jobs=catalogue.count_open(db, now, jobs.IN_INDIA),
        remote_india_jobs=catalogue.count_open(db, now, jobs.REMOTE_FOR_INDIA),
        remote_unknown_jobs=catalogue.count_open(
            db, now, Job.remote_status == "remote", Job.india_eligible.is_(None)
        ),
        direct_employer_jobs=catalogue.count_open(db, now, jobs.DIRECT),
        aggregator_jobs=catalogue.count_open(db, now, Job.source_type == "JOB_AGGREGATOR"),
        early_career_jobs=catalogue.count_open(db, now, jobs.EARLY),
        employers=sum(
            board.status == "active" and board.enabled for board in catalogue.list_boards(db)
        ),
        last_success_at=max((s.last_success_at for s in states if s.last_success_at), default=None),
        by_city=_ordered(catalogue.count_by_city(db, now)),
        by_employment_type=_ordered(catalogue.count_by_employment_type(db, now)),
        by_category=_ordered(catalogue.count_by_category(db, now)),
        by_country=_ordered(catalogue.count_by_country(db, now)),
        by_source=_ordered({names.get(key, key): n for key, n in by_source.items()}),
    )


def _ordered(counts: dict[str, int]) -> list[NamedCount]:
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [NamedCount(name=name, count=count) for name, count in ordered]


def list_providers(db: Session, settings: Settings) -> list[ProviderAdminInfo]:
    now = utcnow()
    states = catalogue.provider_states(db)
    active = catalogue.count_by_provider(db, now)
    inactive = catalogue.count_inactive_by_provider(db)
    runs = catalogue.last_runs(db)
    result = []
    for key, provider in all_providers(settings).items():
        info = provider.info
        state = states.get(key) or ProviderState(provider=key, enabled=True, consecutive_failures=0)
        due = next_due(provider, state)
        usable = provider.configured and state.enabled
        result.append(
            ProviderAdminInfo(
                **_source_info(provider, states.get(key), active.get(key, 0)).model_dump(),
                enabled=state.enabled,
                configured=provider.configured,
                missing_settings=[
                    name for name in info.credentials if getattr(settings, name.lower()) is None
                ],
                documentation=info.documentation,
                terms=info.terms,
                sync_interval_hours=info.sync_interval.total_seconds() / 3600,
                running=is_running(state, now),
                overdue=usable and due is not None and due < now - info.sync_interval,
                next_sync_at=due if usable else None,
                consecutive_failures=state.consecutive_failures,
                inactive_jobs=inactive.get(key, 0),
                last_run=SyncRunInfo.model_validate(runs[key]) if key in runs else None,
            )
        )
    return result


def set_enabled(db: Session, settings: Settings, key: str, enabled: bool) -> None:
    if key not in all_providers(settings):
        raise NotFoundError("Unknown job provider.")
    provider_state(db, key).enabled = enabled
    db.commit()


def providers_to_sync(
    db: Session, settings: Settings, key: str | None, only_due: bool
) -> list[str]:
    """Usable providers for a manual or external synchronisation."""
    providers = all_providers(settings)
    if key is not None and key not in providers:
        raise NotFoundError("Unknown job provider.")
    now = utcnow()
    selected = []
    for name, provider in providers.items():
        if key is not None and name != key:
            continue
        state = provider_state(db, name)
        if not provider.configured or not state.enabled or is_running(state, now):
            continue
        if only_due and not is_due(provider, state, now):
            continue
        selected.append(name)
    return selected


def provider_query(text: str) -> ProviderQuery:
    """Reduce a sentence to search words. Only this is sent to the providers."""
    country = city = None
    rest = text
    if found := place_in_query(text):
        place, words = found
        rest = re.sub(rf"(\b(in|near|at|from)\s+)?{re.escape(words)}", " ", rest, count=1)
        if len(place.countries) == 1:
            country = country_code(next(iter(place.countries)))
        city = place.name if place.is_city else None
    remote = bool(re.search(r"\b(remote|work from home|wfh)\b", text, re.I))
    level = detect_level(text)
    rest = _LEVEL_WORDS.sub(" ", rest)
    keywords = [word for word in re.findall(r"[\w+#./-]+", rest) if word.lower() not in STOPWORDS]
    return ProviderQuery(
        keywords=" ".join(keywords)[:100],
        country=country,
        city=city,
        internship=detect_employment_type(text) == "internship",
        entry_level=level == "entry",
        remote=remote,
    )


def live_search(
    session_factory: SessionFactory,
    settings: Settings,
    text: str,
    options: SyncOptions | None = None,
) -> LiveSearchResponse:
    """Ask the providers that support searching, and add what they find."""
    if not settings.job_live_search_enabled:
        raise ForbiddenError("Live search is switched off.")
    query = provider_query(text)
    results = []
    for key, provider in all_providers(settings).items():
        if not provider.info.supports_search or not provider.configured:
            continue
        name = provider.info.name
        with session_factory() as db:
            if not provider_state(db, key).enabled:
                continue
            if catalogue.recently_searched(db, key, query.label(), utcnow() - _SEARCH_AGAIN_AFTER):
                results.append(LiveSearchSource(name=name, status="recently_searched"))
                continue
        run = synchronise(session_factory, settings, provider, "search", query, options)
        if run is None:
            results.append(LiveSearchSource(name=name, status="unavailable"))
        else:
            results.append(
                LiveSearchSource(
                    name=name,
                    status="failed" if run.status == "failed" else "searched",
                    found=run.fetched,
                    new=run.created,
                )
            )
    return LiveSearchResponse(
        sources=results, found=sum(r.found for r in results), new=sum(r.new for r in results)
    )
