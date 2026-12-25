from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile, status
from pydantic import Field

from app.api.deps import CurrentUser, DbDep, RetrieverDep, SettingsDep
from app.core.errors import ConflictError, PayloadTooLargeError, UnsupportedFileError
from app.jobs.ingestion import ARBEITNOW_SOURCE, fetch_arbeitnow, parse_csv
from app.models import Job
from app.repositories import jobs as job_repository
from app.schemas.jobs import (
    ExternalIngestRequest,
    IngestResponse,
    JobCreate,
    JobDetail,
    JobFacets,
    JobFilters,
    JobPage,
    JobSearchRequest,
    JobSearchResponse,
    JobSort,
    JobSummary,
)
from app.services import job_service, matching_service

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _detail(job: Job, user_id: int) -> JobDetail:
    detail = JobDetail.model_validate(job)
    detail.is_owner = job.owner_id == user_id
    return detail


class JobListQuery(JobFilters):
    sort: JobSort = "newest"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=12, ge=1, le=50)


@router.get("")
def list_jobs(user: CurrentUser, db: DbDep, query: Annotated[JobListQuery, Query()]) -> JobPage:
    jobs, total = job_repository.list_page(
        db, user.id, query, query.sort, query.page, query.page_size
    )
    items = [JobSummary.model_validate(job) for job in jobs]
    return JobPage(items=items, total=total, page=query.page, page_size=query.page_size)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_job(data: JobCreate, user: CurrentUser, db: DbDep, retriever: RetrieverDep) -> JobDetail:
    """Add a single job. It is visible to you only."""
    _, created = job_service.ingest(db, retriever, [data], source="Manual entry", owner_id=user.id)
    if not created:
        raise ConflictError("This job is already in the catalogue.")
    return _detail(created[0], user.id)


@router.get("/facets")
def get_facets(user: CurrentUser, db: DbDep) -> JobFacets:
    """Categories and locations that occur in the visible jobs."""
    categories, locations = job_repository.distinct_values(db, user.id)
    return JobFacets(categories=categories, locations=locations)


@router.post("/ingest")
def ingest_csv(
    file: Annotated[UploadFile, File(description="CSV file with one job per row")],
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
) -> IngestResponse:
    """Import jobs from CSV. Needs the columns title, company, location and description."""
    if not (file.filename or "").lower().endswith(".csv"):
        raise UnsupportedFileError("Upload a .csv file.")
    limit = settings.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise PayloadTooLargeError(f"The file is larger than {settings.max_upload_mb} MB.")
    parsed = parse_csv(content)
    response, _ = job_service.ingest(
        db, retriever, parsed.jobs, source="CSV import", owner_id=user.id, errors=parsed.errors
    )
    return response


@router.post("/ingest/external")
def ingest_external(
    data: ExternalIngestRequest, user: CurrentUser, db: DbDep, retriever: RetrieverDep
) -> IngestResponse:
    """Import current openings from the public Arbeitnow job board API."""
    records = fetch_arbeitnow(data.query, data.limit)
    response, _ = job_service.ingest(
        db, retriever, records, source=ARBEITNOW_SOURCE, owner_id=user.id
    )
    return response


@router.post("/search")
def search_jobs(
    data: JobSearchRequest,
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
) -> JobSearchResponse:
    """Natural-language search with hybrid retrieval."""
    hits, total, interpretation = job_service.search(db, retriever, data, user.id)
    context = matching_service.load_context(db, user, retriever, settings)
    if context is not None:
        jobs = job_repository.get_many(db, [hit.job.id for hit in hits])
        for hit in hits:
            hit.match_score = context.score(jobs[hit.job.id]).score
    return JobSearchResponse(
        items=hits,
        total=total,
        page=data.page,
        page_size=data.page_size,
        interpretation=interpretation,
    )


@router.get("/{job_id}")
def get_job(job_id: int, user: CurrentUser, db: DbDep) -> JobDetail:
    return _detail(job_service.get_job(db, job_id, user.id), user.id)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: int, user: CurrentUser, db: DbDep, retriever: RetrieverDep) -> None:
    """Delete a job that you imported."""
    job_service.delete_job(db, retriever, job_id, user.id)
