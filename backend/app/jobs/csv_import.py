"""Read jobs from CSV files."""

import csv
import io
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from app.core.errors import UnprocessableError
from app.schemas.jobs import JobCreate, RowError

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
