"""Turn a provider listing into the fields of a catalogue job.

Values that the source does not state are derived only from explicit wording (a level in
the title, "3+ years of experience") and otherwise stay unknown.
"""

import re
from typing import Any

from app.jobs.eligibility import assess
from app.jobs.preprocessing import (
    classify_category,
    content_hash,
    education_level_in,
    extract_years,
    split_skills,
)
from app.jobs.schemas import ProviderJob
from app.utils.levels import (
    detect_employment_type,
    detect_level,
    is_graduate_program,
    level_from_years,
)
from app.utils.places import normalise_location
from app.utils.text import clean_text, stable_hash

# Raise this when the rules below change, so that known listings are processed again.
VERSION = 2

# Suffixes such as (m/w/d), and requisition numbers, are not part of the profession.
_GENDER = re.compile(
    r"\s*[(\[]\s*(?:all genders?|gn|[mwfdxih](?:\s*[/|,*]\s*[mwfdxih*]){1,4})\s*[)\]]"
    r"|\s*[-–|]?\s*\b(?:[mwf]\s*/\s*[mwfd]\s*/\s*[dxi]|h/f|f/h)\b",
    re.I,
)
_REQUISITION = re.compile(
    r"\s*[(\[#-]*\s*\b(?:req|job id|ref)\.?[\s:#-]*[a-z]*\d{3,}\s*[)\]]?\s*$", re.I
)
_FULL_TIME = re.compile(r"\bfull[- ]?time\b|\bvollzeit\b", re.I)
_OTHER_HOURS = re.compile(r"\bpart[- ]?time\b|\bteilzeit\b|\bintern(ship)?\b|\bfreelance\b", re.I)
# "20 years of experience" is usually the age of the company.
_MAX_PLAUSIBLE_YEARS = 15


def normalise_title(title: str) -> str:
    cleaned = _REQUISITION.sub("", _GENDER.sub("", re.sub(r"\s+", " ", title)))
    return cleaned.strip(" -–|,") or title.strip()


def payload_hash(listing: ProviderJob) -> str:
    """Changes whenever the provider states something new about a listing."""
    return stable_hash([VERSION, listing.model_dump(mode="json")])


def job_fields(listing: ProviderJob, source_name: str) -> dict[str, Any]:
    """Column values of ``Job`` for a listing."""
    title = normalise_title(listing.title)
    company = re.sub(r"\s+", " ", listing.company)
    description = clean_text(listing.description)
    required, preferred = split_skills(description)
    location = normalise_location(listing.location, listing.countries)

    min_years, max_years = extract_years(description)
    if min_years is not None and min_years > _MAX_PLAUSIBLE_YEARS:
        min_years = max_years = None

    employment_type = listing.employment_type or detect_employment_type(title)
    if (
        employment_type is None
        and _FULL_TIME.search(description)
        and not _OTHER_HOURS.search(description)
    ):
        employment_type = "full_time"

    # The title is more specific than the level a board assigns automatically.
    level = detect_level(title) or listing.experience_level
    if level is None and min_years is not None:
        level = level_from_years(min_years)

    category = classify_category(title)
    if category == "Other" and listing.category_hint:
        category = classify_category(listing.category_hint)

    eligibility = assess(
        listing.remote_status, list(location.countries), location.text, description
    )
    return {
        "title": title,
        "company": company,
        "location": location.text,
        "country": ", ".join(location.countries) or None,
        "cities": ", ".join(location.cities) or None,
        "states": ", ".join(location.states) or None,
        "remote_status": listing.remote_status,
        "remote_scope": eligibility.scope,
        "india_eligible": eligibility.india,
        "is_graduate_program": is_graduate_program(title),
        "department": listing.department,
        "rules_version": VERSION,
        "category": category,
        "description": description,
        "description_is_excerpt": listing.description_is_excerpt,
        "required_skills": required,
        "preferred_skills": preferred,
        "min_years": min_years,
        "max_years": max_years,
        "experience_level": level,
        "education_level": education_level_in(description),
        "education_requirement": "",
        "employment_type": employment_type,
        "salary_min": listing.salary_min,
        "salary_max": listing.salary_max,
        "salary_currency": listing.salary_currency,
        "salary_period": listing.salary_period,
        "salary_text": listing.salary_text,
        "source_name": source_name,
        "source_type": listing.source_type,
        "ats_provider": listing.ats_provider,
        "employer_careers_url": listing.careers_url,
        "external_job_id": listing.external_id,
        "source_url": listing.source_url,
        "original_application_url": listing.application_url,
        "source_published_at": listing.published_at,
        "source_date_is_update": listing.date_is_update,
        "expires_at": listing.expires_at,
        "content_hash": content_hash(
            title,
            company,
            location.text,
            description,
            required,
            preferred,
            category,
        ),
    }
