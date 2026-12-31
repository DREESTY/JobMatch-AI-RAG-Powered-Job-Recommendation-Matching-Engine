from typing import Annotated

from fastapi import APIRouter, File, Query, Request, UploadFile, status
from pydantic import Field

from app.api.deps import (
    CurrentUser,
    DbDep,
    OptionalUser,
    RetrieverDep,
    SessionFactoryDep,
    SettingsDep,
)
from app.core.errors import ConflictError, PayloadTooLargeError, UnsupportedFileError
from app.core.rate_limit import live_search_limiter, search_limiter
from app.jobs.csv_import import parse_csv
from app.models import Job, User
from app.repositories import catalogue
from app.repositories import jobs as job_repository
from app.schemas.catalogue import (
    CatalogueStatistics,
    CompanyInfo,
    JobSourceInfo,
    LiveSearchRequest,
    LiveSearchResponse,
    SyncStatus,
)
from app.schemas.jobs import (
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
from app.services import catalogue_service, job_service, matching_service

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _id(user: User | None) -> int | None:
    return user.id if user else None


def _detail(job: Job, user_id: int | None) -> JobDetail:
    detail = JobDetail.model_validate(job)
    detail.is_owner = user_id is not None and job.owner_id == user_id
    return detail


class JobListQuery(JobFilters):
    sort: JobSort = "newest"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=12, ge=1, le=50)


@router.get("")
def list_jobs(user: OptionalUser, db: DbDep, query: Annotated[JobListQuery, Query()]) -> JobPage:
    """Open jobs. They can be browsed without an account."""
    jobs, total = job_repository.list_page(
        db, _id(user), query, query.sort, query.page, query.page_size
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
def get_facets(user: OptionalUser, db: DbDep) -> JobFacets:
    """Filter values that occur in the open jobs."""
    return JobFacets(**job_repository.distinct_values(db, _id(user)))


@router.get("/sources")
def get_sources(db: DbDep, settings: SettingsDep) -> list[JobSourceInfo]:
    """Supported job providers and whether they currently deliver jobs."""
    return catalogue_service.list_sources(db, settings)


@router.get("/companies")
def get_companies(db: DbDep) -> list[CompanyInfo]:
    """Employers in the directory, with their careers pages."""
    return [CompanyInfo.model_validate(board) for board in catalogue.list_boards(db)]


@router.get("/sync/status")
def get_sync_status(db: DbDep, settings: SettingsDep) -> SyncStatus:
    """How current the catalogue is."""
    return catalogue_service.sync_status(db, settings)


@router.get("/statistics")
def get_statistics(db: DbDep, settings: SettingsDep) -> CatalogueStatistics:
    """Counts of open jobs, calculated from the database."""
    return catalogue_service.statistics(db, settings)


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


@router.post("/search")
def search_jobs(
    data: JobSearchRequest,
    request: Request,
    user: OptionalUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
) -> JobSearchResponse:
    """Natural-language search with hybrid retrieval over the stored jobs."""
    client = request.client.host if request.client else "unknown"
    search_limiter.hit(f"user:{user.id}" if user else f"address:{client}")
    hits, total, interpretation = job_service.search(db, retriever, data, _id(user))
    context = matching_service.load_context(db, user, retriever, settings) if user else None
    if context is not None:
        jobs = job_repository.get_many(db, [hit.job.id for hit in hits])
        context.prepare(jobs)
        for hit in hits:
            hit.match_score = context.score(jobs[hit.job.id]).score
    return JobSearchResponse(
        items=hits,
        total=total,
        page=data.page,
        page_size=data.page_size,
        interpretation=interpretation,
    )


@router.post("/search/live")
def search_live(
    data: LiveSearchRequest,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
    retriever: RetrieverDep,
    session_factory: SessionFactoryDep,
) -> LiveSearchResponse:
    """Ask the job providers for new listings and add them to the catalogue.

    Only the job title words, place and work mode are sent, nothing about the user.
    """
    live_search_limiter.hit(f"user:{user.id}")
    result = catalogue_service.live_search(session_factory, settings, data.query)
    if result.found:
        retriever.sync(db)
    return result


@router.get("/{job_id}")
def get_job(job_id: int, user: OptionalUser, db: DbDep) -> JobDetail:
    return _detail(job_service.get_job(db, job_id, _id(user)), _id(user))


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: int, user: CurrentUser, db: DbDep, retriever: RetrieverDep) -> None:
    """Delete a job that you imported."""
    job_service.delete_job(db, retriever, job_id, user.id)
