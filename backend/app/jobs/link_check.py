"""Careful detection of application links that no longer work.

A few links per round, one per host, each at most once a week, and only where robots.txt
allows it. Only "not found" counts, and only when it is repeated: many sites refuse
scripts although the page is fine, so every other answer proves nothing.
"""

import ipaddress
import logging
import socket
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, load_only

from app.jobs.freshness import currently_open
from app.jobs.providers.base import USER_AGENT
from app.models import Job

logger = logging.getLogger(__name__)

PER_ROUND = 5
CHECK_AGAIN = timedelta(days=7)
CONFIRM_AFTER = timedelta(days=1)
_BROKEN_AFTER = 2


def check_links(db: Session, now: datetime, transport: httpx.BaseTransport | None = None) -> int:
    """Check a few application links. Returns how many are newly known to be broken."""
    due = or_(
        Job.link_checked_at.is_(None),
        Job.link_checked_at < now - CHECK_AGAIN,
        (Job.link_failures == 1) & (Job.link_checked_at < now - CONFIRM_AFTER),
    )
    candidates = db.scalars(
        select(Job)
        .where(
            currently_open(now),
            Job.owner_id.is_(None),
            Job.original_application_url.is_not(None),
            due,
        )
        .options(
            load_only(
                Job.original_application_url,
                Job.link_checked_at,
                Job.link_failures,
                Job.link_status,
            )
        )
        .order_by(Job.link_checked_at.is_not(None), Job.link_checked_at, Job.id.desc())
        .limit(200)
    )
    hosts: set[str] = set()
    broken = 0
    with httpx.Client(
        timeout=10, headers={"User-Agent": USER_AGENT}, transport=transport
    ) as client:
        for job in candidates:
            url = job.original_application_url or ""
            host = urlsplit(url).hostname or ""
            if host in hosts:
                continue
            hosts.add(host)
            status = _status(client, url, resolve=transport is None)
            job.link_checked_at = now
            if status in {404, 410}:
                job.link_failures += 1
                if job.link_failures >= _BROKEN_AFTER and job.link_status != "broken":
                    job.link_status = "broken"
                    broken += 1
            elif status is not None and status < 400:
                job.link_status, job.link_failures = "ok", 0
            if len(hosts) >= PER_ROUND:
                break
    db.commit()
    return broken


def _status(client: httpx.Client, url: str, *, resolve: bool) -> int | None:
    """HTTP status of a link, or None if it may not or cannot be checked."""
    if resolve and not _is_public(urlsplit(url).hostname or ""):
        return None
    try:
        if not _allowed(client, url):
            return None
        # Redirects are not followed: their target was not validated.
        response = client.head(url)
        if response.status_code in {404, 405, 410, 501}:
            # Some servers do not implement HEAD. The body is not downloaded.
            with client.stream("GET", url) as answer:
                return answer.status_code
        return response.status_code
    except (httpx.HTTPError, ValueError):
        return None


def _allowed(client: httpx.Client, url: str) -> bool:
    parts = urlsplit(url)
    answer = client.get(f"{parts.scheme}://{parts.netloc}/robots.txt", follow_redirects=False)
    if answer.status_code >= 500 or answer.status_code in {401, 403, 429}:
        return False
    rules = RobotFileParser()
    rules.parse(answer.text.splitlines() if answer.is_success else [])
    return rules.can_fetch(USER_AGENT, url)


def _is_public(host: str) -> bool:
    try:
        found = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return all(ipaddress.ip_address(entry[4][0]).is_global for entry in found)
