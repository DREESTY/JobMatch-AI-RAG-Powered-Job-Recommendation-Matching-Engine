from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status

from app.api.deps import (
    DbDep,
    RetrieverDep,
    SessionFactoryDep,
    SettingsDep,
    get_admin,
    get_sync_caller,
)
from app.jobs.scheduler import run_selected
from app.repositories import catalogue
from app.schemas.catalogue import (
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
