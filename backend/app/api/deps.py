import hmac
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import COOKIE_NAME, decode_access_token
from app.database.session import get_db, new_session
from app.jobs.ingestion import SessionFactory
from app.llm.client import LLMClient, get_llm_client
from app.models import User
from app.rag.retriever import JobRetriever, get_retriever
from app.services.file_storage import FileStorage, get_storage

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[Session, Depends(get_db)]
RetrieverDep = Annotated[JobRetriever, Depends(get_retriever)]
StorageDep = Annotated[FileStorage, Depends(get_storage)]
LLMDep = Annotated[LLMClient | None, Depends(get_llm_client)]

_bearer = HTTPBearer(auto_error=False, description="Token returned by /api/auth/login")


def get_optional_user(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User | None:
    """The signed-in user, or None for a visitor."""
    token = credentials.credentials if credentials else request.cookies.get(COOKIE_NAME)
    decoded = decode_access_token(token, settings) if token else None
    if decoded is not None:
        user_id, version, issued_at = decoded
        user = db.get(User, user_id)
        if user is not None and user.token_version == version:
            request.state.signed_in_at = issued_at
            return user
    return None


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def get_current_user(user: OptionalUser) -> User:
    if user is None:
        raise UnauthorizedError("Please log in to continue.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise ForbiddenError("Only administrators can do this.")
    return user


AdminUser = Annotated[User, Depends(get_admin)]


def get_sync_caller(request: Request, user: OptionalUser, settings: SettingsDep) -> None:
    """Allow an administrator, or an external scheduler that knows JOB_SYNC_TOKEN."""
    expected = settings.job_sync_token
    given = request.headers.get("X-Sync-Token", "")
    if expected and hmac.compare_digest(given.encode(), expected.get_secret_value().encode()):
        return
    get_admin(get_current_user(user))


def get_session_factory() -> SessionFactory:
    """For work that outlives the request, or commits on its own."""
    return new_session


SessionFactoryDep = Annotated[SessionFactory, Depends(get_session_factory)]
