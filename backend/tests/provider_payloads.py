"""Shortened copies of real provider responses, and helpers to serve them."""

from collections.abc import Callable
from typing import Any

import httpx

from app.core.config import Settings
from app.jobs.ingestion import SyncOptions
from app.jobs.providers.base import ProviderClient

LONG_TEXT = (
    "We are looking for a Python developer to build data pipelines for our analytics team. "
    "You have 3+ years of professional experience with Python, SQL and Docker. "
    "You review code, write tests and improve the monitoring of our production services."
)


def settings_with(**overrides: Any) -> Settings:
    return Settings(
        **{
            "_env_file": None,
            "environment": "test",
            "jwt_secret": "x" * 40,
            "job_sync_queries": ["python developer"],
            "job_sync_max_pages": 3,
            "job_max_retries": 2,
            **overrides,
        }
    )


def arbeitnow_job(slug: str = "python-developer-berlin-1", **overrides: Any) -> dict[str, Any]:
    return {
        "slug": slug,
        "company_name": "Prior Labs",
        "title": "Python Developer (m/w/d)",
        "description": f"<p>{LONG_TEXT}</p>",
        "remote": False,
        "url": f"https://www.arbeitnow.com/jobs/companies/prior-labs/{slug}",
        "tags": ["Engineering"],
        "job_types": ["Full Time"],
        "location": "Berlin",
        "created_at": 1798288813,
        **overrides,
    }


def remotive_job(number: int = 1, **overrides: Any) -> dict[str, Any]:
    return {
        "id": number,
        "url": f"https://remotive.com/remote-jobs/software-development/developer-{number}",
        "title": f"Backend Developer {number}",
        "company_name": f"Company {number}",
        "category": "Software Development",
        "tags": ["python"],
        "job_type": "full_time",
        "publication_date": "2026-12-17T08:53:56",
        "candidate_required_location": "USA",
        "salary": "$75k - $95k",
        "description": f"<p>{LONG_TEXT} Team {number}.</p>",
        **overrides,
    }


def himalayas_job(slug: str = "refold-ai/jobs/sdet-automation", **overrides: Any) -> dict[str, Any]:
    return {
        "title": "SDET - Automation",
        "companyName": "Refold AI",
        "companySlug": "refold-ai",
        "employmentType": "Full Time",
        "minSalary": None,
        "maxSalary": None,
        "salaryPeriod": "annual",
        "seniority": ["Mid-level"],
        "currency": None,
        "locationRestrictions": ["India"],
        "categories": ["SDET"],
        "parentCategories": ["Developer"],
        "description": f"<h3>About the role</h3><p>{LONG_TEXT}</p>",
        "pubDate": 1798254296,
        "expiryDate": 4102444800,
        "applicationLink": f"https://himalayas.app/companies/{slug}?utm_source=api",
        "guid": f"https://himalayas.app/companies/{slug}",
        **overrides,
    }


def jobicy_job(number: int = 171824, **overrides: Any) -> dict[str, Any]:
    return {
        "id": number,
        "url": f"https://jobicy.com/jobs/{number}-senior-software-engineer",
        "jobTitle": "Senior Software Engineer (AI &amp; Tooling)",
        "companyName": "Nebius",
        "jobIndustry": ["Software Engineering"],
        "jobType": ["Full-Time"],
        "jobGeo": "Europe",
        "jobLevel": "Senior",
        "jobDescription": f"<p>{LONG_TEXT}</p>",
        "pubDate": "2026-12-26T11:31:29+00:00",
        "expiryDate": "2099-01-25T23:59:59+00:00",
        **overrides,
    }


def adzuna_job(number: str = "42", **overrides: Any) -> dict[str, Any]:
    return {
        "id": number,
        "title": "<strong>Python</strong> Developer",
        "description": "Build data pipelines with Python and SQL for a growing analytics team in…",
        "company": {"display_name": "Example Ltd"},
        "location": {"display_name": "Bangalore, Karnataka", "area": ["India", "Karnataka"]},
        "category": {"label": "IT Jobs", "tag": "it-jobs"},
        "created": "2026-12-20T10:00:00Z",
        "redirect_url": f"https://www.adzuna.in/land/ad/{number}?se=abc",
        "contract_time": "full_time",
        "salary_min": 900000,
        "salary_max": 1200000,
        "salary_is_predicted": "0",
        **overrides,
    }


def jooble_job(number: int = 77, **overrides: Any) -> dict[str, Any]:
    return {
        "id": number,
        "title": "Data Analyst",
        "location": "Pune",
        "snippet": "...analyse sales data with <b>SQL</b> and build dashboards for managers...",
        "salary": "17,600 INR",
        "source": "example.com",
        "type": "Full-time",
        "link": f"https://in.jooble.org/jdp/{number}",
        "company": "ABC Corp",
        "updated": "2026-12-15T12:55:35.3870000",
        **overrides,
    }


Handler = Callable[[httpx.Request], httpx.Response]


def client_for(settings: Settings, handler: Handler) -> ProviderClient:
    return ProviderClient(
        settings, transport=httpx.MockTransport(handler), sleep=lambda _seconds: None
    )


def offline(handler: Handler) -> SyncOptions:
    return SyncOptions(transport=httpx.MockTransport(handler), sleep=lambda _seconds: None)
