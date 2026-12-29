"""Sign-in with Google: OpenID Connect, authorization code flow with PKCE.

A Google account is recognised by its subject (``sub``), never by its email address alone.
If a new Google account has the address of an existing JobMatch AI account, the two are
connected only after the password of that account was entered. Otherwise, somebody who
controls the address at Google could take over the account, and somebody who registered
the address first could share the account of its owner.
"""

import base64
import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import login_limiter
from app.core.security import ALGORITHM, verify_password
from app.models import User, utcnow
from app.repositories import users

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]

FLOW_COOKIE = "jobmatch_google_flow"
LINK_COOKIE = "jobmatch_google_link"
COOKIE_PATH = "/api/auth/google"
FLOW_MINUTES = 10

_KEYS_LIFETIME = 3600
_KEYS_MIN_INTERVAL = 30


class GoogleSignInError(AppError):
    """``code`` is also what the login page gets to explain the problem."""

    def __init__(self, code: str, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.code = code
        self.status_code = status_code


class LinkRequiredError(Exception):
    """An account with this address exists. Its password has to be entered first."""

    def __init__(self, user: User):
        self.user = user


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str
    name: str


def _failed() -> GoogleSignInError:
    return GoogleSignInError("google_failed", "Signing in with Google failed. Please try again.")


def _expired() -> GoogleSignInError:
    return GoogleSignInError("google_expired", "This sign-in has expired. Please start again.")


def require_configured(settings: Settings) -> None:
    if not settings.google_configured:
        raise GoogleSignInError(
            "google_not_configured", "Sign-in with Google is not set up on this server.", 503
        )


def safe_path(path: str | None) -> str | None:
    """Only a path on this site, so that a crafted link cannot send users elsewhere."""
    if path and len(path) <= 500 and re.fullmatch(r"/(?![/\\])[^\s\\\x00-\x1f]*", path):
        return path
    return None


# --- Signed, short-lived cookies ------------------------------------------------------
# They have an audience, which session tokens do not have. Neither can replace the other.


def _seal(settings: Settings, audience: str, claims: dict[str, Any]) -> str:
    assert settings.jwt_secret is not None
    expires = datetime.now(UTC) + timedelta(minutes=FLOW_MINUTES)
    payload = {**claims, "aud": audience, "exp": expires}
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def _unseal(settings: Settings, audience: str, value: str | None) -> dict[str, Any]:
    assert settings.jwt_secret is not None
    try:
        claims: dict[str, Any] = jwt.decode(
            value or "",
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            audience=audience,
            options={"require": ["exp", "aud"]},
        )
    except jwt.PyJWTError:
        raise _expired() from None
    return claims


def start(settings: Settings, next_path: str | None) -> tuple[str, str]:
    """The address at Google, and the value of the cookie that ties the answer to this browser."""
    require_configured(settings)
    assert settings.google_client_id is not None
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    digest = hashlib.sha256(verifier.encode()).digest()
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_callback_url,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
            # Without this, logging out and in again would silently pick the same account.
            "prompt": "select_account",
        }
    )
    flow = {"state": state, "nonce": nonce, "verifier": verifier, "next": safe_path(next_path)}
    return f"{AUTHORIZE_URL}?{query}", _seal(settings, FLOW_COOKIE, flow)


def finish(
    settings: Settings, cookie: str | None, state: str, code: str
) -> tuple[GoogleIdentity, str | None]:
    """Check Google's answer. Returns the identity and the page to continue with."""
    require_configured(settings)
    flow = _unseal(settings, FLOW_COOKIE, cookie)
    if not hmac.compare_digest(str(flow["state"]).encode(), state.encode()):
        raise _expired()
    id_token = _exchange(settings, code, flow["verifier"])
    return _verify(settings, id_token, flow["nonce"]), flow["next"]


def _exchange(settings: Settings, code: str, verifier: str) -> str:
    assert settings.google_client_secret is not None
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret.get_secret_value(),
        "redirect_uri": settings.google_callback_url,
    }
    try:
        with httpx.Client(timeout=15) as client:
            response = client.post(TOKEN_URL, data=data)
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("Google could not be reached to sign in (%s)", type(exc).__name__)
        raise _failed() from None
    if not response.is_success or not isinstance(body.get("id_token"), str):
        # "invalid_client" or "redirect_uri_mismatch" tell the operator what to correct.
        reason = re.sub(r"[^a-z_]", "", str(body.get("error", "")))[:40]
        logger.error("Google refused a sign-in (HTTP %d, %s)", response.status_code, reason)
        raise _failed()
    token: str = body["id_token"]
    return token


class _KeyStore:
    """Google's public signing keys, which change every few days."""

    def __init__(self) -> None:
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched = float("-inf")
        self._lock = threading.Lock()

    def get(self, key_id: str) -> jwt.PyJWK | None:
        with self._lock:
            age = time.monotonic() - self._fetched
            if age > _KEYS_LIFETIME or (key_id not in self._keys and age > _KEYS_MIN_INTERVAL):
                with httpx.Client(timeout=15) as client:
                    response = client.get(KEYS_URL)
                response.raise_for_status()
                keys = jwt.PyJWKSet.from_dict(response.json()).keys
                self._keys = {key.key_id: key for key in keys if key.key_id}
                self._fetched = time.monotonic()
            return self._keys.get(key_id)

    def clear(self) -> None:
        with self._lock:
            self._keys, self._fetched = {}, float("-inf")


key_store = _KeyStore()


def _verify(settings: Settings, id_token: str, nonce: str) -> GoogleIdentity:
    """Check signature, issuer, audience, expiry and nonce of an ID token."""
    try:
        key = key_store.get(str(jwt.get_unverified_header(id_token).get("kid", "")))
        if key is None:
            raise jwt.InvalidKeyError("unknown key")
        claims = jwt.decode(
            id_token,
            key.key,
            algorithms=["RS256"],
            audience=settings.google_client_id,
            issuer=ISSUERS,
            leeway=30,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except (jwt.PyJWTError, httpx.HTTPError, ValueError) as exc:
        logger.warning("An ID token was not accepted (%s)", type(exc).__name__)
        raise _failed() from None
    given = str(claims.get("nonce", ""))
    if not hmac.compare_digest(given.encode(), nonce.encode()):
        logger.warning("An ID token was not accepted (nonce)")
        raise _failed()
    if claims.get("azp", settings.google_client_id) != settings.google_client_id:
        logger.warning("An ID token was not accepted (authorised party)")
        raise _failed()
    email = users.normalise_email(str(claims.get("email", "")))
    if claims.get("email_verified") is not True or not email or len(email) > 254:
        raise GoogleSignInError(
            "google_unverified", "Google has not verified the email address of this account."
        )
    name = " ".join(str(claims.get("name") or email.partition("@")[0]).split())[:120]
    return GoogleIdentity(str(claims["sub"]), email, name)


def sign_in(db: Session, identity: GoogleIdentity) -> tuple[User, bool]:
    """The account of this identity, and whether it was just created."""
    user = db.scalar(select(User).where(User.google_sub == identity.subject))
    if user is not None:
        return user, False
    existing = users.get_by_email(db, identity.email)
    if existing is not None:
        if existing.google_sub is not None or existing.password_hash is None:
            raise GoogleSignInError(
                "google_conflict", "This account belongs to a different Google account.", 409
            )
        raise LinkRequiredError(existing)
    user = User(
        name=identity.name,
        email=identity.email,
        password_hash=None,
        google_sub=identity.subject,
        email_verified_at=utcnow(),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two simultaneous sign-ins; the next attempt finds the account
        db.rollback()
        raise _failed() from None
    return user, True


def link_ticket(
    settings: Settings, user: User, identity: GoogleIdentity, next_path: str | None
) -> str:
    claims = {"user": user.id, "google": identity.subject, "email": identity.email}
    return _seal(settings, LINK_COOKIE, {**claims, "next": next_path})


def link(
    db: Session, settings: Settings, ticket: str | None, password: str, client_ip: str
) -> tuple[User, str | None]:
    """Connect the Google account to an existing one after its password was entered."""
    claims = _unseal(settings, LINK_COOKIE, ticket)
    user = db.get(User, claims["user"])
    if user is None or user.email != claims["email"] or user.google_sub is not None:
        raise _expired()
    key = f"{client_ip}:{user.email}"
    login_limiter.check(key)
    if not verify_password(password, user.password_hash):
        login_limiter.record_failure(key)
        raise GoogleSignInError("wrong_password", "The password is incorrect.", 403)
    login_limiter.reset(key)
    user.google_sub = claims["google"]
    # Google has verified the address, and the password shows that the account is theirs.
    user.email_verified_at = user.email_verified_at or utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise GoogleSignInError(
            "google_conflict", "This Google account is already connected.", 409
        ) from None
    return user, claims["next"]
