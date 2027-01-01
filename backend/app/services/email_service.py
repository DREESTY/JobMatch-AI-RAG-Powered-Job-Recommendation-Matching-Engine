"""Account emails, sent through Resend.

Without credentials, a production server refuses to send (``EmailNotConfiguredError``)
instead of pretending. Any other server writes the message to ``storage/outbox``, where
only somebody with access to the machine can read it. Recipients, links and tokens are
never logged.
"""

import logging
import re
import time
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
ATTEMPTS = 2
RETRY_SECONDS = 1.0


class EmailNotConfiguredError(AppError):
    status_code = 503
    code = "email_not_configured"


@dataclass(frozen=True)
class Message:
    subject: str
    html: str
    text: str


def available(settings: Settings) -> bool:
    """Whether messages go anywhere. A development server has its outbox."""
    return settings.email_configured or settings.environment != "production"


def require_delivery(settings: Settings) -> None:
    """Fail early, and for every address alike, if this server cannot send email."""
    if not available(settings):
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
    headers = {
        "Authorization": f"Bearer {settings.resend_api_key.get_secret_value()}",
        "User-Agent": "JobMatchAI/1.0",
        # Resend delivers a repeated request with the same key only once.
        "Idempotency-Key": uuid4().hex,
    }
    body = {
        "from": settings.email_from,
        "to": [to],
        "subject": message.subject,
        "html": message.html,
        "text": message.text,
    }
    problem = ""
    with httpx.Client(timeout=15, transport=transport) as client:
        for attempt in range(ATTEMPTS):
            if attempt:
                time.sleep(RETRY_SECONDS)
            try:
                response = client.post(RESEND_URL, headers=headers, json=body)
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
                continue
            if response.is_success:
                return
            problem = f"HTTP {response.status_code}, {_reason(response)}"
            if response.status_code != 429 and response.status_code < 500:
                break  # a wrong key or an unverified domain does not get better
    logger.error("The email provider did not accept a message (%s)", problem)
    raise UpstreamError("The email could not be sent. Please try again later.")


def _reason(response: httpx.Response) -> str:
    """Resend's name for the error, e.g. "validation_error". Its message can contain addresses."""
    try:
        name = str(response.json().get("name", ""))
    except (ValueError, AttributeError):
        name = ""
    return re.sub(r"[^a-z_]", "", name)[:40] or "unknown"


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
        ["Somebody asked to reset the password of your JobMatch AI account."],
        ("Choose a new password", link),
        "If this was not you, ignore this email. Your password stays as it is.",
        expiry=f"The link works once and expires after {minutes} minutes.",
    )


def email_verification(name: str, link: str, hours: int) -> Message:
    return _message(
        "Confirm your email address for JobMatch AI",
        name,
        ["Please confirm that this address belongs to you."],
        ("Confirm email address", link),
        "If you did not create an account, ignore this email.",
        expiry=f"The link works once and expires after {hours} hours.",
    )


def password_changed(name: str, link: str) -> Message:
    return _message(
        "Your JobMatch AI password was changed",
        name,
        ["The password of your account was just changed. All other sessions were signed out."],
        ("Reset the password", link),
        "If this was you, there is nothing to do. If not, reset your password now.",
    )


def google_sign_in(name: str, link: str) -> Message:
    return _message(
        "You sign in to JobMatch AI with Google",
        name,
        [
            "Somebody asked to reset the password of your JobMatch AI account. Your account has "
            "no password here, because you sign in with Google.",
            'Choose "Continue with Google" on the login page. If you cannot get into your Google '
            "account, only Google can help you recover it.",
        ],
        ("Go to the login page", link),
        "If this was not you, ignore this email. Nothing has changed.",
    )


_FONT = "font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def _message(
    subject: str,
    name: str,
    paragraphs: list[str],
    action: tuple[str, str],
    closing: str,
    expiry: str = "",
) -> Message:
    label, link = action
    parts = [f"Hello {name},", *paragraphs, f"{label}:\n{link}", expiry, closing]
    text = "\n\n".join(part for part in parts if part)
    # Tables and inline styles, because email programs support little else.
    style = f"margin:0 0 16px;{_FONT};font-size:16px;line-height:1.55;color:#1d1b3a"
    small = f"{_FONT};font-size:13px;line-height:1.55;color:#62627c"
    body = "".join(f'<p style="{style}">{escape(part)}</p>' for part in paragraphs)
    url = escape(link)
    note = (
        f'<p style="margin:0 0 20px;padding:12px 16px;border-radius:10px;background:#efebfe;'
        f'{_FONT};font-size:14px;color:#1d1b3a">{escape(expiry)}</p>'
        if expiry
        else ""
    )
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(subject)}</title></head>"
        '<body style="margin:0;padding:0;background:#f5f5fb">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        '<td align="center" style="padding:32px 16px">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="max-width:560px;background:#fff;border-radius:16px;overflow:hidden">'
        f'<tr><td style="padding:22px 32px;background:#12143a;{_FONT};font-size:20px;'
        'font-weight:700;color:#fff">JobMatch <span style="color:#b9a8ff">AI</span></td></tr>'
        '<tr><td style="padding:32px">'
        f'<h1 style="margin:0 0 20px;{_FONT};font-size:22px;line-height:1.3;color:#12143a">'
        f"{escape(subject)}</h1>"
        f'<p style="{style}">Hello {escape(name)},</p>{body}'
        f'<p style="margin:26px 0"><a href="{url}" style="display:inline-block;padding:13px 24px;'
        f"border-radius:12px;background:#6d4aed;{_FONT};font-size:16px;font-weight:700;"
        f'color:#fff;text-decoration:none">{escape(label)}</a></p>{note}'
        f'<p style="{style}">{escape(closing)}</p>'
        f'<p style="margin:0;padding-top:16px;border-top:1px solid #e6e6f0;{small}">'
        "If the button does not work, copy this address into your browser:<br>"
        f'<a href="{url}" style="color:#5b38d8;word-break:break-all">{url}</a></p>'
        f'</td></tr></table><p style="margin:20px 0 0;{small}">'
        "You get this email because of a request for your JobMatch AI account.</p>"
        "</td></tr></table></body></html>"
    )
    return Message(subject, html, text)
