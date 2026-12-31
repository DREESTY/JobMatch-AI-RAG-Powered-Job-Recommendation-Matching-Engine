from typing import Annotated

from fastapi import APIRouter, File, UploadFile

from app.api.deps import CurrentUser, DbDep, RetrieverDep, SettingsDep, StorageDep
from app.schemas.profile import ProfileResponse, ProfileUpdate, ResumeUploadResponse
from app.services import profile_service

router = APIRouter(prefix="/resume", tags=["Resume & profile"])


@router.post("/upload")
def upload_resume(
    file: Annotated[UploadFile, File(description="PDF or DOCX resume")],
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    storage: StorageDep,
) -> ResumeUploadResponse:
    """Parse a resume and replace the extracted profile fields. Preferences are kept."""
    # One byte over the limit is enough to detect an oversized file.
    content = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    profile, result = profile_service.import_resume(
        db, user, file.filename or "", content, retriever.embeddings, settings, storage
    )
    return ResumeUploadResponse(
        profile=profile_service.to_response(user, profile),
        detected_sections=result.detected_sections,
        warnings=result.warnings,
    )


@router.get("/profile")
def get_profile(user: CurrentUser, db: DbDep) -> ProfileResponse:
    return profile_service.to_response(user, profile_service.get_or_create(db, user))


@router.put("/profile")
def update_profile(
    data: ProfileUpdate, user: CurrentUser, db: DbDep, retriever: RetrieverDep
) -> ProfileResponse:
    profile = profile_service.update_profile(db, user, data, retriever.embeddings)
    return profile_service.to_response(user, profile)


@router.delete("/file")
def delete_resume_file(user: CurrentUser, db: DbDep, storage: StorageDep) -> ProfileResponse:
    """Delete the stored file and raw text but keep the structured profile."""
    return profile_service.to_response(user, profile_service.delete_resume(db, user, storage))
