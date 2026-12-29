"""Bring stored jobs up to date with the current derivation rules.

Listings that a source sends again are derived afresh anyway. This covers the others,
for example jobs imported before eligibility for India was assessed.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.jobs.eligibility import assess
from app.jobs.normalization import VERSION, normalise_title
from app.models import Job
from app.utils.levels import detect_level, is_graduate_program, level_from_years
from app.utils.places import WORLDWIDE, normalise_location

logger = logging.getLogger(__name__)

_BATCH = 200


def refresh_derived_fields(db: Session) -> int:
    """Recompute place, eligibility and level from the stored listing. Idempotent."""
    updated = 0
    while True:
        jobs = db.scalars(select(Job).where(Job.rules_version < VERSION).limit(_BATCH)).all()
        if not jobs:
            break
        for job in jobs:
            derive(job)
        updated += len(jobs)
        db.commit()
    if updated:
        logger.info("Derived fields refreshed for %d jobs", updated)
    return updated


def derive(job: Job) -> None:
    place = normalise_location(job.location)
    # The stored countries may come from the source itself, so they are only filled in.
    if not job.country and place.countries and job.location != WORLDWIDE:
        job.country = ", ".join(place.countries)
    if "India" in job.countries:
        job.cities = ", ".join(place.cities) or None
        job.states = ", ".join(place.states) or None
    eligibility = assess(job.remote_status, job.countries, job.location, job.description)
    job.india_eligible, job.remote_scope = eligibility.india, eligibility.scope
    title = normalise_title(job.title)
    job.is_graduate_program = is_graduate_program(title)
    if job.owner_id is None:  # Users know the level of the jobs that they enter.
        level = detect_level(title)
        if level is None and job.experience_level == "entry" and job.min_years is not None:
            level = level_from_years(job.min_years)
        job.experience_level = level or job.experience_level
    job.rules_version = VERSION
