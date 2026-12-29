"""Password recovery and email verification with single-use links."""

import hashlib
import logging
import secrets
from datetime import timedelta
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, RateLimitedError, UpstreamError
from app.core.security import hash_password
from app.jobs.ingestion import SessionFactory
from app.models import AccountToken, User, utcnow
from app.repositories import users
from app.services import email_service

logger = logging.getLogger(__name__)

Purpose = Literal["password_reset", "verify_email"]

RESET_MINUTES = 30
VERIFY_HOURS = 24
# Counted in the database, so the limit also holds after a restart.
MAX_PER_HOUR = 4


class InvalidTokenError(AppError):
    code = "invalid_token"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _issue(db: Session, user: User, purpose: Purpose, lifetime: timedelta) -> str | None:
    """A new token, which replaces older ones. None if too many were requested."""
    now = utcnow()
    # Locking the user row makes two simultaneous requests wait for each other.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    recent = db.scalar(
        select(func.count())
        .select_from(AccountToken)
        .where(
            AccountToken.user_id == user.id,
            AccountToken.purpose == purpose,
            AccountToken.created_at > now - timedelta(hours=1),
        )
    )
    if (recent or 0) >= MAX_PER_HOUR:
        db.rollback()
        return None
    revoke_all(db, user.id, purpose)
    token = secrets.token_urlsafe(32)
    db.add(
        AccountToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=_hash(token),
            email=user.email,
            created_at=now,
            expires_at=now + lifetime,
        )
    )
    db.commit()
    return token


def revoke_all(db: Session, user_id: int, purpose: Purpose) -> None:
    db.execute(
        update(AccountToken)
        .where(
            AccountToken.user_id == user_id,
            AccountToken.purpose == purpose,
            AccountToken.used_at.is_(None),
            AccountToken.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )


def _find(db: Session, token: str, purpose: Purpose) -> tuple[AccountToken, User]:
    row = db.scalar(
        select(AccountToken).where(
            AccountToken.token_hash == _hash(token), AccountToken.purpose == purpose
        )
    )
    user = db.get(User, row.user_id) if row else None
    if (
        row is None
        or user is None
        or row.used_at is not None
        or row.revoked_at is not None
        or row.expires_at <= utcnow()
        or row.email != user.email
    ):
        raise InvalidTokenError("This link is invalid, was already used or has expired.")
    return row, user


def _consume(db: Session, row: AccountToken) -> None:
    """Mark a token as used. Only one of two simultaneous requests succeeds."""
    result = db.execute(
        update(AccountToken)
        .where(
            AccountToken.id == row.id,
            AccountToken.used_at.is_(None),
            AccountToken.revoked_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    if not result.rowcount:  # type: ignore[attr-defined]
        db.rollback()
        raise InvalidTokenError("This link is invalid, was already used or has expired.")


def _link(settings: Settings, page: str, token: str) -> str:
    # The part after # is not sent to servers, so the token stays out of access logs.
    return f"{settings.app_base_url}/{page}#token={token}"


def send_password_reset(session_factory: SessionFactory, settings: Settings, email: str) -> None:
    """Send a reset link if the address has an account.

    Runs after the response, so neither its content nor its timing reveals the answer.
    """
    with session_factory() as db:
        user = users.get_by_email(db, email)
        if user is None:
            return
        if not user.has_password:
            _explain_google_sign_in(settings, user)
            return
        token = _issue(db, user, "password_reset", timedelta(minutes=RESET_MINUTES))
        if token is None:
            logger.info("A password reset was requested too often and is ignored")
            return
        message = email_service.password_reset(
            user.name, _link(settings, "reset-password", token), RESET_MINUTES
        )
        try:
            email_service.send(settings, user.email, message)
        except AppError:
            # Already logged. A link that nobody received must not stay valid.
            revoke_all(db, user.id, "password_reset")
            db.commit()


def _explain_google_sign_in(settings: Settings, user: User) -> None:
    """There is no password to reset. Only the owner of the address gets to know that."""
    message = email_service.google_sign_in(user.name, f"{settings.app_base_url}/login")
    try:
        email_service.send(settings, user.email, message)
    except AppError as exc:
        logger.warning("No note about signing in with Google was sent (%s)", exc.code)


def check_reset_token(db: Session, token: str) -> None:
    _find(db, token, "password_reset")


def reset_password(db: Session, token: str, new_password: str) -> User:
    """Set a new password and sign out every session."""
    row, user = _find(db, token, "password_reset")
    _consume(db, row)
    revoke_all(db, user.id, "password_reset")
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    # Whoever opened the link controls the mailbox.
    user.email_verified_at = user.email_verified_at or utcnow()
    db.commit()
    return user


def send_verification(db: Session, settings: Settings, user: User) -> None:
    """Send a verification link. Raises an error if that is not possible."""
    email_service.require_delivery(settings)
    token = _issue(db, user, "verify_email", timedelta(hours=VERIFY_HOURS))
    if token is None:
        raise RateLimitedError("Too many verification emails. Please try again in an hour.")
    message = email_service.email_verification(
        user.name, _link(settings, "verify-email", token), VERIFY_HOURS
    )
    try:
        email_service.send(settings, user.email, message)
    except UpstreamError:
        revoke_all(db, user.id, "verify_email")
        db.commit()
        raise


def verify_email(db: Session, token: str) -> None:
    row, user = _find(db, token, "verify_email")
    _consume(db, row)
    user.email_verified_at = utcnow()
    db.commit()


def send_verification_later(
    session_factory: SessionFactory, settings: Settings, user_id: int
) -> None:
    """After registration. A failure is logged; the user can ask for a new email."""
    with session_factory() as db:
        user = db.get(User, user_id)
        if user is not None:
            try:
                send_verification(db, settings, user)
            except AppError as exc:
                logger.warning("No verification email was sent (%s)", exc.code)


def confirm_password_change(
    session_factory: SessionFactory, settings: Settings, user_id: int
) -> None:
    """Tell the owner of the account. The change itself has already happened."""
    with session_factory() as db:
        user = db.get(User, user_id)
        if user is not None:
            link = f"{settings.app_base_url}/forgot-password"
            try:
                email_service.send(
                    settings, user.email, email_service.password_changed(user.name, link)
                )
            except AppError as exc:
                logger.warning("No password change notice was sent (%s)", exc.code)
