"""Shortened copies of real responses of the applicant tracking systems."""

from typing import Any

from tests.provider_payloads import LONG_TEXT


def greenhouse_job(number: int = 4001, **overrides: Any) -> dict[str, Any]:
    return {
        "id": number,
        "title": "Software Engineer",
        "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{number}",
        "location": {"name": "Bengaluru, India"},
        "content": f"&lt;p&gt;{LONG_TEXT}&lt;/p&gt;",
        "departments": [{"name": "Engineering"}],
        "first_published": "2026-12-20T04:30:00-05:00",
        "updated_at": "2026-12-24T04:30:00-05:00",
        **overrides,
    }


def lever_job(identifier: str = "a1b2", **overrides: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "text": "Data Analyst Intern",
        "categories": {
            "location": "Pune", "allLocations": ["Pune"], "commitment": "Internship",
            "department": "Data", "team": "Analytics",
        },
        "country": "IN",
        "workplaceType": "hybrid",
        "descriptionPlain": LONG_TEXT,
        "lists": [{"text": "What you do", "content": "<li>Write SQL</li>"}],
        "additionalPlain": "",
        "createdAt": 1798288813000,
        "hostedUrl": f"https://jobs.lever.co/acme/{identifier}",
        "applyUrl": f"https://jobs.lever.co/acme/{identifier}/apply",
        **overrides,
    }  # fmt: skip


def ashby_job(identifier: str = "c3d4", **overrides: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "title": "AI Engineer",
        "department": "Engineering",
        "team": "Models",
        "employmentType": "FullTime",
        "location": "Chennai",
        "address": {"postalAddress": {"addressCountry": "India"}},
        "secondaryLocations": [],
        "workplaceType": "OnSite",
        "isRemote": False,
        "isListed": True,
        "publishedAt": "2026-12-21T10:00:00.000+00:00",
        "jobUrl": f"https://jobs.ashbyhq.com/acme/{identifier}",
        "applyUrl": f"https://jobs.ashbyhq.com/acme/{identifier}/application",
        "descriptionHtml": f"<p>{LONG_TEXT}</p>",
        **overrides,
    }


def smartrecruiters_job(identifier: str = "744000", **overrides: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "name": "Backend Developer",
        "releasedDate": "2026-12-19T08:00:00.000Z",
        "location": {
            "city": "Hyderabad", "country": "in", "remote": False, "hybrid": False,
            "fullLocation": "Hyderabad, Telangana, India",
        },
        "department": {"label": "Technology"},
        "typeOfEmployment": {"label": "Full-time"},
        "experienceLevel": {"id": "entry_level"},
        "postingUrl": f"https://jobs.smartrecruiters.com/Acme/{identifier}-backend-developer",
        "applyUrl": f"https://jobs.smartrecruiters.com/Acme/{identifier}?oga=true",
        "jobAd": {"sections": {"jobDescription": {"title": "Job", "text": LONG_TEXT}}},
        **overrides,
    }  # fmt: skip


def workable_job(identifier: str = "E5F6", **overrides: Any) -> dict[str, Any]:
    return {
        "shortcode": identifier,
        "title": "Machine Learning Engineer",
        "employment_type": "Full-time",
        "telecommuting": False,
        "department": "AI",
        "url": f"https://apply.workable.com/j/{identifier}",
        "application_url": f"https://apply.workable.com/j/{identifier}/apply",
        "published_on": "2026-12-18",
        "locations": [{"city": "Noida", "region": "Uttar Pradesh", "country": "India"}],
        "description": f"<p>{LONG_TEXT}</p>",
        **overrides,
    }


LISTINGS = {
    "greenhouse": greenhouse_job,
    "lever": lever_job,
    "lever_eu": lever_job,
    "ashby": ashby_job,
    "smartrecruiters": smartrecruiters_job,
    "workable": workable_job,
}


def envelope(key: str, jobs: list[dict[str, Any]]) -> Any:
    if key.startswith("lever"):
        return jobs
    if key == "smartrecruiters":
        return {"totalFound": len(jobs), "content": jobs}
    return {"jobs": jobs}
