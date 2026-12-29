"""Password hashing and JWT handling."""

from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings

ALGORITHM = "HS256"
COOKIE_NAME = "jobmatch_session"

_hasher = PasswordHasher()
# Verified when an email is unknown, so response time does not reveal which accounts exist.
_DUMMY_HASH = _hasher.hash("timing-equaliser")


# The passwords that are tried first in an attack and still meet the other rules.
_COMMON = frozenset({
    "password1", "password12", "password123", "passw0rd", "p@ssw0rd", "qwerty123", "qwerty12",
    "abc12345", "abcd1234", "admin123", "welcome1", "welcome123", "letmein1", "iloveyou1",
    "india123", "1q2w3e4r", "1qaz2wsx", "a1b2c3d4", "test1234", "changeme1",
})  # fmt: skip


def require_strong_password(password: str) -> str:
    """At least one letter and one other character, and not one of the usual suspects."""
    if password.isalpha() or not any(character.isalpha() for character in password):
        raise ValueError("Use letters together with digits or symbols")
    if password.lower() in _COMMON or len(set(password)) < 4:
        raise ValueError("This password is too easy to guess")
    return password


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


def create_access_token(user_id: int, token_version: int, settings: Settings) -> str:
    assert settings.jwt_secret is not None
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> tuple[int, int, int] | None:
    """Return ``(user_id, token_version, issued_at)``, or None when the token is invalid."""
    assert settings.jwt_secret is not None
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "ver", "iat", "exp"]},
        )
        return int(payload["sub"]), int(payload["ver"]), int(payload["iat"])
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
