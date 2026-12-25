from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import UnauthorizedError
from app.core.security import COOKIE_NAME, decode_access_token
from app.database.session import get_db
from app.llm.client import LLMClient, get_llm_client
from app.models import User
from app.rag.retriever import JobRetriever, get_retriever

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[Session, Depends(get_db)]
RetrieverDep = Annotated[JobRetriever, Depends(get_retriever)]
LLMDep = Annotated[LLMClient | None, Depends(get_llm_client)]

_bearer = HTTPBearer(auto_error=False, description="Token returned by /api/auth/login")


def get_current_user(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    token = credentials.credentials if credentials else request.cookies.get(COOKIE_NAME)
    decoded = decode_access_token(token, settings) if token else None
    if decoded is not None:
        user_id, version = decoded
        user = db.get(User, user_id)
        if user is not None and user.token_version == version:
            return user
    raise UnauthorizedError("Please log in to continue.")


CurrentUser = Annotated[User, Depends(get_current_user)]
