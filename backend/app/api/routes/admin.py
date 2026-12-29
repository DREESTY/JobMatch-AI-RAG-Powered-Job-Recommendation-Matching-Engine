from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    DbDep,
    RetrieverDep,
    SessionFactoryDep,
    SettingsDep,
    get_admin,
    get_sync_caller,
)
from app.core.errors import NotFoundError
from app.jobs import directory
from app.jobs.scheduler import run_selected
from app.models import CompanyBoard
from app.repositories import catalogue
from app.schemas.catalogue import (
    CompanyBoardCreate,
    CompanyBoardInfo,
    ProviderAdminInfo,
    ProviderUpdate,
    SyncAccepted,
    SyncRequest,
    SyncRunInfo,
    SyncRunPage,
)
from app.services import catalogue_service

router = APIRouter(prefix="/admin/jobs", tags=["Administration"])


@router.get("/providers", dependencies=[Depends(get_admin)])
def list_providers(db: DbDep, settings: SettingsDep) -> list[ProviderAdminInfo]:
    """Status, schedule and last result of every provider. Contains no credentials."""
    return catalogue_service.list_providers(db, settings)


@router.put("/providers/{key}", dependencies=[Depends(get_admin)])
def update_provider(
    key: str, data: ProviderUpdate, db: DbDep, settings: SettingsDep
) -> list[ProviderAdminInfo]:
    """Enable or disable a provider. Jobs that were already imported stay."""
    catalogue_service.set_enabled(db, settings, key, data.enabled)
    return catalogue_service.list_providers(db, settings)


@router.get("/companies", dependencies=[Depends(get_admin)])
def list_companies(db: DbDep) -> list[CompanyBoardInfo]:
    """The company directory with the state of every board."""
    return [CompanyBoardInfo.model_validate(board) for board in catalogue.list_boards(db)]


@router.post("/companies", status_code=status.HTTP_201_CREATED, dependencies=[Depends(get_admin)])
def add_company(data: CompanyBoardCreate, db: DbDep, settings: SettingsDep) -> CompanyBoardInfo:
    """Add an employer. The board is checked first; an unknown identifier is refused."""
    return CompanyBoardInfo.model_validate(directory.add(db, settings, **data.model_dump()))


@router.put("/companies/{board_id}", dependencies=[Depends(get_admin)])
def update_company(board_id: int, data: ProviderUpdate, db: DbDep) -> CompanyBoardInfo:
    """Include or skip an employer. Jobs that were already imported stay."""
    return CompanyBoardInfo.model_validate(_board(db, board_id, enabled=data.enabled))


@router.post("/companies/{board_id}/verify", dependencies=[Depends(get_admin)])
def verify_company(board_id: int, db: DbDep, settings: SettingsDep) -> CompanyBoardInfo:
    """Ask the applicant tracking system whether the board still exists."""
    board = _board(db, board_id)
    directory.verify(settings, board)
    db.commit()
    return CompanyBoardInfo.model_validate(board)


def _board(db: Session, board_id: int, enabled: bool | None = None) -> CompanyBoard:
    board = db.get(CompanyBoard, board_id)
    if board is None or board.ats is None:
        raise NotFoundError("This employer has no job board in the directory.")
    if enabled is not None:
        board.enabled = enabled
        db.commit()
    return board


@router.post("/sync", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(get_sync_caller)])
def start_sync(
    tasks: BackgroundTasks,
    db: DbDep,
    settings: SettingsDep,
    retriever: RetrieverDep,
    session_factory: SessionFactoryDep,
    data: SyncRequest | None = None,
) -> SyncAccepted:
    """Start a synchronisation in the background.

    Administrators can call it, and so can an external scheduler that sends the value of
    `JOB_SYNC_TOKEN` in the `X-Sync-Token` header.
    """
    data = data or SyncRequest()
    keys = catalogue_service.providers_to_sync(db, settings, data.provider, data.only_due)

    def work() -> None:
        run_selected(session_factory, settings, keys)
        with session_factory() as session:
            retriever.sync(session)

    if keys:
        tasks.add_task(work)
    return SyncAccepted(started=keys)


@router.get("/sync/logs", dependencies=[Depends(get_admin)])
def list_logs(
    db: DbDep,
    provider: Annotated[str, Query(max_length=30)] = "",
    state: Annotated[
        Literal["", "running", "success", "partial", "failed"], Query(alias="status")
    ] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SyncRunPage:
    """Synchronisations and live searches, latest first."""
    runs, total = catalogue.list_runs(db, provider, state, page, page_size)
    items = [SyncRunInfo.model_validate(run) for run in runs]
    return SyncRunPage(items=items, total=total, page=page, page_size=page_size)
