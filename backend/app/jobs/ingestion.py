"""Read jobs from CSV files and external APIs."""

import csv
import io
import re
from dataclasses import dataclass, field

import httpx
from pydantic import ValidationError

from app.core.errors import UnprocessableError, UpstreamError
from app.jobs.preprocessing import html_to_text
from app.schemas.jobs import JobCreate, RowError
from app.utils.skills import category_of, extract_skills
from app.utils.text import tokenize

MAX_CSV_ROWS = 2000

# Common column names in public job datasets, mapped to ours.
_COLUMN_ALIASES = {
    "job_title": "title", "position": "title", "role": "title",
    "company_name": "company", "employer": "company", "organization": "company",
    "job_location": "location", "city": "location",
    "job_description": "description", "details": "description", "summary": "description",
    "skills": "required_skills", "required": "required_skills",
    "skills_required": "required_skills",
    "nice_to_have": "preferred_skills", "optional_skills": "preferred_skills",
    "education": "education_requirement", "education_requirements": "education_requirement",
    "job_type": "employment_type", "type": "employment_type", "work_type": "employment_type",
    "level": "experience_level", "seniority": "experience_level",
    "url": "source_url", "link": "source_url", "job_url": "source_url", "remote": "is_remote",
}  # fmt: skip
_REQUIRED_COLUMNS = {"title", "company", "location", "description"}
_LEVEL_ALIASES = {
    "internship": "intern", "entry_level": "entry", "junior": "entry", "associate": "entry",
    "mid_level": "mid", "mid_senior": "senior", "mid_senior_level": "senior",
    "senior_level": "senior", "principal": "lead", "director": "lead",
}  # fmt: skip


@dataclass
class ParsedJobs:
    jobs: list[JobCreate] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def parse_csv(content: bytes) -> ParsedJobs:
    """Parse a CSV file. Invalid rows are reported and do not stop the others."""
    if not content.strip():
        raise UnprocessableError("The CSV file is empty.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise UnprocessableError("The file is not a text CSV file.")

    reader = csv.reader(io.StringIO(text, newline=""))
    result = ParsedJobs()
    try:
        header = next(reader)
        columns = [_COLUMN_ALIASES.get(_key(name), _key(name)) for name in header]
        if absent := sorted(_REQUIRED_COLUMNS - set(columns)):
            raise UnprocessableError(f"The CSV file is missing columns: {', '.join(absent)}.")
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(result.jobs) + len(result.errors) >= MAX_CSV_ROWS:
                raise UnprocessableError(f"The CSV file has more than {MAX_CSV_ROWS} rows.")
            values: dict[str, str] = {}
            for column, cell in zip(columns, row, strict=False):
                if column in JobCreate.model_fields and cell.strip():
                    values.setdefault(column, cell.strip())
            try:
                result.jobs.append(JobCreate.model_validate(_convert(values)))
            except ValidationError as exc:
                error = exc.errors()[0]
                location = ".".join(str(part) for part in error["loc"])
                message = f"{location}: {error['msg']}" if location else error["msg"]
                result.errors.append(RowError(row=reader.line_num, message=message))
    except csv.Error as exc:
        raise UnprocessableError(f"The CSV file could not be read: {exc}") from exc
    if not result.jobs and not result.errors:
        raise UnprocessableError("The CSV file contains no job rows.")
    return result


def _convert(values: dict[str, str]) -> dict[str, object]:
    converted: dict[str, object] = dict(values)
    for column in ("required_skills", "preferred_skills"):
        if column in values:
            separator = r"[;|]" if re.search(r"[;|]", values[column]) else ","
            converted[column] = [
                item.strip(" []'\"") for item in re.split(separator, values[column])
                if item.strip(" []'\"")
            ]  # fmt: skip
    if "employment_type" in values:
        converted["employment_type"] = _key(values["employment_type"])
    if "experience_level" in values:
        level = _key(values["experience_level"])
        converted["experience_level"] = _LEVEL_ALIASES.get(level, level)
    return converted


ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
ARBEITNOW_SOURCE = "Arbeitnow"
_ARBEITNOW_MAX_PAGES = 3


def fetch_arbeitnow(query: str, limit: int, client: httpx.Client | None = None) -> list[JobCreate]:
    """Fetch current openings from Arbeitnow's free public job board API.

    The API has no search parameter, so filtering happens here. Without a query, only
    postings that mention several technical skills are kept.
    """
    wanted = set(tokenize(query))
    jobs: list[JobCreate] = []
    owns_client = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=True)
    try:
        for page in range(1, _ARBEITNOW_MAX_PAGES + 1):
            response = client.get(ARBEITNOW_URL, params={"page": page})
            response.raise_for_status()
            postings = response.json()["data"]
            for posting in postings:
                description = html_to_text(posting["description"])
                if not _is_relevant(posting, description, wanted):
                    continue
                try:
                    jobs.append(_from_arbeitnow(posting, description))
                except ValidationError:
                    continue  # e.g. a posting without a usable description
                if len(jobs) >= limit:
                    return jobs
            if not postings:
                break
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError("The external job API is unavailable. Please try again later.") from exc
    finally:
        if owns_client:
            client.close()
    return jobs


def _is_relevant(posting: dict, description: str, wanted: set[str]) -> bool:  # type: ignore[type-arg]
    if wanted:
        labels = " ".join([posting["title"], *posting.get("tags", [])])
        return wanted <= set(tokenize(f"{labels} {' '.join(extract_skills(description))}"))
    technical = [s for s in extract_skills(description) if category_of(s) != "Soft Skills"]
    return len(technical) >= 3


def _from_arbeitnow(posting: dict, description: str) -> JobCreate:  # type: ignore[type-arg]
    return JobCreate(
        title=posting["title"][:200],
        company=posting["company_name"][:200],
        location=(posting.get("location") or "Not specified")[:200],
        description=description[:30000],
        is_remote=bool(posting.get("remote")),
        source_url=posting.get("url"),
    )
