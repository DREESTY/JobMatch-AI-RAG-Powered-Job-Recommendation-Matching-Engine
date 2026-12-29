"""Account emails, sent through Resend.

Without credentials, a production server refuses to send (``EmailNotConfiguredError``)
instead of pretending. Any other server writes the message to ``storage/outbox``, where
only somebody with access to the machine can read it. Recipients, links and tokens are
never logged.
"""

import logging
from dataclasses import dataclass
from html import escape
from pathlib import Path
from uuid import uuid4

import httpx

from app.core.config import Settings
from app.core.errors import AppError, UpstreamError
from app.models import utcnow

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
_KEEP_IN_OUTBOX = 20


class EmailNotConfiguredError(AppError):
    status_code = 503
    code = "email_not_configured"


@dataclass(frozen=True)
class Message:
    subject: str
    html: str
    text: str


def require_delivery(settings: Settings) -> None:
    """Fail early, and for every address alike, if this server cannot send email."""
    if settings.environment == "production" and not settings.email_configured:
        logger.error("RESEND_API_KEY and EMAIL_FROM must be set to send account emails")
        raise EmailNotConfiguredError(
            "This server cannot send email at the moment. Please contact the operator."
        )


def send(
    settings: Settings, to: str, message: Message, transport: httpx.BaseTransport | None = None
) -> None:
    """Deliver a message. Raises UpstreamError if the provider does not accept it."""
    require_delivery(settings)
    if not settings.email_configured:
        _write_to_outbox(settings, to, message)
        return
    assert settings.resend_api_key is not None
    try:
        with httpx.Client(timeout=15, transport=transport) as client:
            response = client.post(
                RESEND_URL,
                headers={
                    "Authorization": f"Bearer {settings.resend_api_key.get_secret_value()}",
                    "User-Agent": "JobMatchAI/1.0",
                },
                json={
                    "from": settings.email_from,
                    "to": [to],
                    "subject": message.subject,
                    "html": message.html,
                    "text": message.text,
                },
            )
    except httpx.HTTPError as exc:
        logger.error("An email could not be sent (%s)", type(exc).__name__)
        raise UpstreamError("The email could not be sent. Please try again later.") from None
    if not response.is_success:
        logger.error("The email provider refused a message (HTTP %d)", response.status_code)
        raise UpstreamError("The email could not be sent. Please try again later.")


def _write_to_outbox(settings: Settings, to: str, message: Message) -> None:
    folder = outbox(settings)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{utcnow():%Y%m%d-%H%M%S-%f}-{uuid4().hex[:6]}.txt"
    text = f"To: {to}\nSubject: {message.subject}\n\n{message.text}\n"
    (folder / name).write_text(text, encoding="utf-8")
    for old in sorted(folder.glob("*.txt"))[:-_KEEP_IN_OUTBOX]:
        old.unlink(missing_ok=True)
    logger.warning("Email is not configured. The message is in the outbox: app.cli outbox")


def outbox(settings: Settings) -> Path:
    return settings.storage_dir / "outbox"


def last_in_outbox(settings: Settings) -> str | None:
    files = sorted(outbox(settings).glob("*.txt"))
    return files[-1].read_text(encoding="utf-8") if files else None


def password_reset(name: str, link: str, minutes: int) -> Message:
    return _message(
        "Reset your JobMatch AI password",
        name,
        [
            "Somebody asked to reset the password of your JobMatch AI account.",
            f"The link works once and expires after {minutes} minutes.",
        ],
        ("Choose a new password", link),
        "If this was not you, ignore this email. Your password stays as it is.",
    )


def email_verification(name: str, link: str, hours: int) -> Message:
    return _message(
        "Confirm your email address for JobMatch AI",
        name,
        [
            "Please confirm that this address belongs to you.",
            f"The link works once and expires after {hours} hours.",
        ],
        ("Confirm email address", link),
        "If you did not create an account, ignore this email.",
    )


def password_changed(name: str, link: str) -> Message:
    return _message(
        "Your JobMatch AI password was changed",
        name,
        ["The password of your account was just changed. All other sessions were signed out."],
        ("Reset the password", link),
        "If this was not you, reset your password now.",
    )


def _message(
    subject: str, name: str, paragraphs: list[str], action: tuple[str, str], closing: str
) -> Message:
    label, link = action
    text = "\n\n".join([f"Hello {name},", *paragraphs, f"{label}:\n{link}", closing])
    style = "margin:0 0 16px;font:16px/1.5 Arial,sans-serif;color:#1d1b3a"
    body = "".join(f'<p style="{style}">{escape(part)}</p>' for part in paragraphs)
    html = (
        '<!doctype html><html lang="en"><body style="margin:0;padding:24px;background:#f5f5fb">'
        '<div style="max-width:520px;margin:auto;padding:32px;background:#fff;border-radius:16px">'
        '<p style="margin:0 0 24px;font:700 20px Arial,sans-serif;color:#5b38d8">JobMatch AI</p>'
        f'<p style="{style}">Hello {escape(name)},</p>{body}'
        f'<p style="margin:24px 0"><a href="{escape(link)}" style="display:inline-block;'
        "padding:12px 20px;border-radius:10px;background:#5b38d8;color:#fff;"
        f'font:700 16px Arial,sans-serif;text-decoration:none">{escape(label)}</a></p>'
        f'<p style="{style}">{escape(closing)}</p></div></body></html>'
    )
    return Message(subject, html, text)
