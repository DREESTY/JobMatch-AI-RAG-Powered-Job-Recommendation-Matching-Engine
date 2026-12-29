"""Registry of the supported job providers."""

from app.core.config import Settings
from app.jobs.providers.adzuna import AdzunaProvider
from app.jobs.providers.arbeitnow import ArbeitnowProvider
from app.jobs.providers.ats import ATS_PROVIDER_CLASSES
from app.jobs.providers.base import JobProvider
from app.jobs.providers.himalayas import HimalayasProvider
from app.jobs.providers.jobicy import JobicyProvider
from app.jobs.providers.jooble import JoobleProvider
from app.jobs.providers.remotive import RemotiveProvider

PROVIDER_CLASSES: tuple[type[JobProvider], ...] = (
    *ATS_PROVIDER_CLASSES,
    HimalayasProvider,
    ArbeitnowProvider,
    JobicyProvider,
    RemotiveProvider,
    AdzunaProvider,
    JoobleProvider,
)


def all_providers(settings: Settings) -> dict[str, JobProvider]:
    return {cls.info.key: cls(settings) for cls in PROVIDER_CLASSES}
