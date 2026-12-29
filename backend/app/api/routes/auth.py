from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Header, Request, Response, status

from app.api.deps import CurrentUser, DbDep, SessionFactoryDep, SettingsDep
from app.core.config import Settings
from app.core.rate_limit import reset_address_limiter, reset_client_limiter, token_limiter
from app.core.security import COOKIE_NAME, create_access_token
from app.llm.client import llm_state
from app.models import User
from app.repositories import users
from app.schemas.auth import (
    AccountDelete,
    AccountUpdate,
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    PasswordChange,
    RegisterRequest,
    ResetPasswordRequest,
    SettingsUpdate,
    UserResponse,
    VerifyEmailRequest,
)
from app.schemas.matching import UserSettings
from app.services import account_mail_service, auth_service, email_service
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
    data: RegisterRequest,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    tasks: BackgroundTasks,
    session_factory: SessionFactoryDep,
) -> AuthResponse:
    """Create an account and send a link to confirm the email address."""
    user = auth_service.register(db, data)
    tasks.add_task(account_mail_service.send_verification_later, session_factory, settings, user.id)
    return _start_session(response, user, settings)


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


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    data: ForgotPasswordRequest,
    request: Request,
    settings: SettingsDep,
    tasks: BackgroundTasks,
    session_factory: SessionFactoryDep,
) -> MessageResponse:
    """Request a link to reset the password. The answer is the same for every address."""
    email_service.require_delivery(settings)
    reset_client_limiter.hit(_client(request))
    reset_address_limiter.hit(users.normalise_email(data.email))
    tasks.add_task(account_mail_service.send_password_reset, session_factory, settings, data.email)
    return MessageResponse(
        detail="If this address has an account, a link to reset the password is on its way.",
        local_outbox=not settings.email_configured,
    )


@router.get("/verify-reset-token")
def verify_reset_token(
    request: Request,
    db: DbDep,
    token: Annotated[str, Header(alias="X-Reset-Token", min_length=20, max_length=200)],
) -> MessageResponse:
    """Check a reset link without using it up.

    The token is sent in a header, because addresses end up in access logs.
    """
    token_limiter.hit(_client(request))
    account_mail_service.check_reset_token(db, token)
    return MessageResponse(detail="This link is valid.")


@router.post("/reset-password")
def reset_password(
    data: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    tasks: BackgroundTasks,
    session_factory: SessionFactoryDep,
) -> MessageResponse:
    """Set a new password with a reset link. Every session is signed out."""
    token_limiter.hit(_client(request))
    user = account_mail_service.reset_password(db, data.token, data.new_password)
    tasks.add_task(account_mail_service.confirm_password_change, session_factory, settings, user.id)
    response.delete_cookie(COOKIE_NAME)
    return MessageResponse(detail="Your password was changed. Please log in.")


@router.post("/verify-email")
def verify_email(data: VerifyEmailRequest, request: Request, db: DbDep) -> MessageResponse:
    """Confirm the email address with the link that was sent to it."""
    token_limiter.hit(_client(request))
    account_mail_service.verify_email(db, data.token)
    return MessageResponse(detail="Your email address is confirmed.")


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
def resend_verification(user: CurrentUser, db: DbDep, settings: SettingsDep) -> MessageResponse:
    """Send another link to confirm your email address."""
    if user.email_verified:
        return MessageResponse(detail="Your email address is already confirmed.")
    account_mail_service.send_verification(db, settings, user)
    return MessageResponse(
        detail="A new link is on its way.", local_outbox=not settings.email_configured
    )


@account_router.put("")
def update_account(
    data: AccountUpdate,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
    tasks: BackgroundTasks,
    session_factory: SessionFactoryDep,
) -> UserResponse:
    previous = user.email
    updated = auth_service.update_account(db, user, data)
    if updated.email != previous:
        tasks.add_task(
            account_mail_service.send_verification_later, session_factory, settings, user.id
        )
    return UserResponse.model_validate(updated)


@account_router.post("/password")
def change_password(
    data: PasswordChange,
    response: Response,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
    tasks: BackgroundTasks,
    session_factory: SessionFactoryDep,
) -> AuthResponse:
    """Change the password. Other sessions are signed out."""
    tasks.add_task(account_mail_service.confirm_password_change, session_factory, settings, user.id)
    return _start_session(response, auth_service.change_password(db, user, data), settings)


@account_router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    data: AccountDelete, response: Response, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> None:
    auth_service.delete_account(db, user, data.password, settings)
    response.delete_cookie(COOKIE_NAME)


def _settings_response(user: User, settings: Settings) -> UserSettings:
    llm = llm_state(settings)
    return UserSettings(
        ai_explanations_enabled=user.ai_explanations_enabled,
        ranking_weights=weights_for(user, settings),
        uses_default_weights=not user.ranking_weights,
        ranking_priorities=settings.ranking_priorities,
        llm_available=llm.status == "ready",
        llm_status=llm.status,
        llm_provider=llm.provider,
        llm_model=llm.model,
        llm_setting=llm.missing_setting,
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
