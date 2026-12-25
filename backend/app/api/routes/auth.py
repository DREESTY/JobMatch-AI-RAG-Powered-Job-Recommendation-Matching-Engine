from fastapi import APIRouter, Request, Response, status

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.config import Settings
from app.core.security import COOKIE_NAME, create_access_token
from app.models import User
from app.schemas.auth import (
    AccountDelete,
    AccountUpdate,
    AuthResponse,
    LoginRequest,
    PasswordChange,
    RegisterRequest,
    SettingsUpdate,
    UserResponse,
)
from app.schemas.matching import UserSettings
from app.services import auth_service
from app.services.matching_service import weights_for

router = APIRouter(prefix="/auth", tags=["Authentication"])
account_router = APIRouter(prefix="/account", tags=["Account"])


def _start_session(response: Response, user: User, settings: Settings) -> AuthResponse:
    token = create_access_token(user.id, user.token_version, settings)
    # HTTP-only: scripts cannot read it. SameSite=Lax: other sites cannot post with it.
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    return AuthResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    data: RegisterRequest, response: Response, db: DbDep, settings: SettingsDep
) -> AuthResponse:
    return _start_session(response, auth_service.register(db, data), settings)


@router.post("/login")
def login(
    data: LoginRequest, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> AuthResponse:
    client_ip = request.client.host if request.client else "unknown"
    return _start_session(response, auth_service.authenticate(db, data, client_ip), settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME)


@router.get("/me")
def me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@account_router.put("")
def update_account(data: AccountUpdate, user: CurrentUser, db: DbDep) -> UserResponse:
    return UserResponse.model_validate(auth_service.update_account(db, user, data))


@account_router.post("/password")
def change_password(
    data: PasswordChange, response: Response, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> AuthResponse:
    """Change the password. Other sessions are signed out."""
    return _start_session(response, auth_service.change_password(db, user, data), settings)


@account_router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    data: AccountDelete, response: Response, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> None:
    auth_service.delete_account(db, user, data.password, settings)
    response.delete_cookie(COOKIE_NAME)


def _settings_response(user: User, settings: Settings) -> UserSettings:
    return UserSettings(
        ai_explanations_enabled=user.ai_explanations_enabled,
        ranking_weights=weights_for(user, settings),
        uses_default_weights=not user.ranking_weights,
        llm_available=settings.llm_configured,
    )


@account_router.get("/settings")
def get_user_settings(user: CurrentUser, settings: SettingsDep) -> UserSettings:
    return _settings_response(user, settings)


@account_router.put("/settings")
def update_user_settings(
    data: SettingsUpdate, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> UserSettings:
    user.ai_explanations_enabled = data.ai_explanations_enabled
    user.ranking_weights = data.ranking_weights.model_dump() if data.ranking_weights else None
    db.commit()
    return _settings_response(user, settings)
