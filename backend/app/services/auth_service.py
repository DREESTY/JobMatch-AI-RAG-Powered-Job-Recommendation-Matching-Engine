import shutil
import time

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, ForbiddenError, UnauthorizedError
from app.core.rate_limit import login_limiter
from app.core.security import hash_password, verify_password
from app.models import User
from app.repositories import users
from app.schemas.auth import AccountUpdate, LoginRequest, PasswordChange, RegisterRequest

# Accounts without a password prove who they are by having signed in just now.
RECENT_SIGN_IN_SECONDS = 15 * 60


class ReauthenticationRequiredError(ForbiddenError):
    code = "sign_in_again"


def register(db: Session, data: RegisterRequest) -> User:
    user = User(
        name=data.name,
        email=users.normalise_email(data.email),
        password_hash=hash_password(data.password),
    )
    db.add(user)
    _commit_unique_email(db)
    return user


def authenticate(db: Session, data: LoginRequest, client_ip: str) -> User:
    key = f"{client_ip}:{users.normalise_email(data.email)}"
    login_limiter.check(key)
    user = users.get_by_email(db, data.email)
    if not verify_password(data.password, user.password_hash if user else None):
        login_limiter.record_failure(key)
        raise UnauthorizedError("Incorrect email or password.")
    assert user is not None
    login_limiter.reset(key)
    return user


def update_account(db: Session, user: User, data: AccountUpdate) -> User:
    email = users.normalise_email(data.email)
    if email != user.email:
        _require_password(user, data.current_password)
        user.email_verified_at = None  # the new address has to be confirmed again
    user.name = data.name
    user.email = email
    _commit_unique_email(db)
    return user


def change_password(db: Session, user: User, data: PasswordChange) -> User:
    _require_password(user, data.current_password)
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1
    db.commit()
    return user


def delete_account(
    db: Session, user: User, password: str, signed_in_at: float, settings: Settings
) -> None:
    """Remove the account with its profile, imported jobs, results and resume files."""
    if user.has_password:
        _require_password(user, password)
    elif time.time() - signed_in_at > RECENT_SIGN_IN_SECONDS:
        raise ReauthenticationRequiredError("Please sign in with Google again to confirm this.")
    user_id = user.id
    db.delete(user)
    db.commit()
    shutil.rmtree(settings.upload_dir / str(user_id), ignore_errors=True)


def _require_password(user: User, password: str) -> None:
    if not user.has_password:
        raise ConflictError("This account signs in with Google and has no password here.")
    if not verify_password(password, user.password_hash):
        raise ForbiddenError("The current password is incorrect.")


def _commit_unique_email(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("An account with this email already exists.") from exc
