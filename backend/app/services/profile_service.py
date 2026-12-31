"""Candidate profiles: resume upload, manual edits and embeddings."""

from pathlib import PurePath
from uuid import uuid4

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import NotFoundError, PayloadTooLargeError
from app.models import CandidateChunk, CandidateProfile, User, utcnow
from app.rag.documents import candidate_passages
from app.rag.embeddings import EmbeddingService, Vectors
from app.repositories import users
from app.resume.extractor import ExtractionResult, extract_profile, summarise_experience
from app.resume.parser import extract_text
from app.schemas.profile import ProfileContent, ProfileResponse, ProfileUpdate
from app.services.file_storage import FileStorage
from app.utils.skills import group_by_category, normalize_skills
from app.utils.text import stable_hash


def get_or_create(db: Session, user: User) -> CandidateProfile:
    profile = users.get_profile(db, user.id)
    if profile is None:
        # Column defaults only apply on flush, so spell out what callers read before.
        profile = CandidateProfile(
            user_id=user.id,
            preferred_roles=[],
            preferred_locations=[],
            open_to_remote=True,
            preferred_job_types=[],
            strict_experience=False,
            extraction_confidence={},
            **ProfileContent().model_dump(),
        )
        profile.content_hash = _content_hash(profile)
        db.add(profile)
        db.commit()
    return profile


def is_matchable(profile: CandidateProfile) -> bool:
    return bool(profile.skills or profile.experience or profile.projects or profile.summary)


def to_response(user: User, profile: CandidateProfile) -> ProfileResponse:
    fields = {name: getattr(profile, name) for name in ProfileUpdate.model_fields}
    return ProfileResponse(
        **fields,
        name=user.name,
        email=user.email,
        skills_by_category=group_by_category(profile.skills),
        resume_filename=profile.resume_filename,
        resume_uploaded_at=profile.resume_uploaded_at,
        updated_at=profile.updated_at,
        is_matchable=is_matchable(profile),
        experience_summary=summarise_experience(profile.experience),
        extraction_confidence=profile.extraction_confidence or {},
    )


def import_resume(
    db: Session,
    user: User,
    filename: str,
    content: bytes,
    embeddings: EmbeddingService,
    settings: Settings,
    storage: FileStorage,
) -> tuple[CandidateProfile, ExtractionResult]:
    """Replace the extracted part of the profile; job preferences are kept."""
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise PayloadTooLargeError(f"The file is larger than {settings.max_upload_mb} MB.")
    display_name = PurePath(filename.replace("\\", "/")).name[:255]
    text = extract_text(display_name, content)
    result = extract_profile(text)

    profile = get_or_create(db, user)
    previous_path = profile.resume_path
    # The stored name is random: nothing user-supplied ends up in a path.
    relative_path = f"{user.id}/{uuid4().hex}{PurePath(display_name).suffix.lower()}"
    storage.save(relative_path, content)
    try:
        profile.resume_filename = display_name
        profile.resume_path = relative_path
        profile.resume_text = text
        profile.resume_uploaded_at = utcnow()
        _apply(profile, ProfileContent.model_validate(result.profile.model_dump()))
        profile.extraction_confidence = dict(result.profile.confidence)
        _refresh_embeddings(profile, embeddings)
        db.commit()
    except Exception:
        storage.delete(relative_path)
        raise
    if previous_path:
        storage.delete(previous_path)
    return profile, result


def update_profile(
    db: Session, user: User, data: ProfileUpdate, embeddings: EmbeddingService
) -> CandidateProfile:
    profile = get_or_create(db, user)
    _apply(profile, data)
    profile.extraction_confidence = {}  # reviewed by the user
    _refresh_embeddings(profile, embeddings)
    db.commit()
    return profile


def delete_resume(db: Session, user: User, storage: FileStorage) -> CandidateProfile:
    """Delete the stored file and its raw text. The structured profile stays."""
    profile = users.get_profile(db, user.id)
    if profile is None or profile.resume_path is None:
        raise NotFoundError("No resume has been uploaded.")
    path = profile.resume_path
    profile.resume_filename = None
    profile.resume_path = None
    profile.resume_text = None
    profile.resume_uploaded_at = None
    db.commit()
    storage.delete(path)
    return profile


def candidate_vectors(
    db: Session, profile: CandidateProfile, embeddings: EmbeddingService
) -> tuple[list[CandidateChunk], Vectors]:
    """Stored passages with their vectors, re-embedded if the model has changed."""
    if any(chunk.embedding_model != embeddings.name for chunk in profile.chunks) or (
        not profile.chunks and is_matchable(profile)
    ):
        _refresh_embeddings(profile, embeddings)
        db.commit()
    if not profile.chunks:
        return [], np.zeros((0, 0), dtype=np.float32)
    vectors = np.stack([np.frombuffer(c.embedding, dtype=np.float32) for c in profile.chunks])
    return profile.chunks, vectors


def _apply(profile: CandidateProfile, data: ProfileContent) -> None:
    for name, value in data.model_dump(mode="json").items():
        setattr(profile, name, value)
    profile.skills = normalize_skills(data.skills)
    profile.content_hash = _content_hash(profile)


def _content_hash(profile: CandidateProfile) -> str:
    return stable_hash(
        {
            name: getattr(profile, name)
            for name in ProfileUpdate.model_fields
            if name != "phone"  # irrelevant to matching
        }
    )


def _refresh_embeddings(profile: CandidateProfile, embeddings: EmbeddingService) -> None:
    passages = candidate_passages(profile)
    vectors = embeddings.embed([passage.text for passage in passages])
    profile.chunks = [
        CandidateChunk(
            position=position,
            section=passage.section,
            text=passage.text,
            embedding=vector.tobytes(),
            embedding_model=embeddings.name,
        )
        for position, (passage, vector) in enumerate(zip(passages, vectors, strict=True))
    ]
