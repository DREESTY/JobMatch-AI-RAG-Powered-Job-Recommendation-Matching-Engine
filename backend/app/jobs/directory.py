"""The company directory: which employers are read, and through which system.

``data/company_boards.json`` is the starting set. Its entries are copied into the database
once; after that the database decides, so changes by an administrator are kept. An entry
only becomes active when its board has answered, and no identifier is ever guessed.
"""

import json
import logging
from functools import lru_cache

import httpx
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR, Settings
from app.core.errors import ConflictError, UnprocessableError
from app.jobs.providers.ats import ATS_PROVIDER_CLASSES, IDENTIFIER, AtsProvider, Board
from app.jobs.providers.base import ProviderClient, ProviderError
from app.jobs.schemas import safe_external_url
from app.models import CompanyBoard, JobSource, utcnow

logger = logging.getLogger(__name__)

SEED_PATH = BACKEND_DIR / "data" / "company_boards.json"
_CLASSES = {cls.info.key: cls for cls in ATS_PROVIDER_CLASSES}


@lru_cache
def _seed_entries() -> list[dict[str, str]]:
    entries: list[dict[str, str]] = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    return entries


def seed(db: Session) -> int:
    """Add directory entries that the database does not have yet."""
    known = {company.lower() for company in db.scalars(select(CompanyBoard.company))}
    boards = {(row.ats, row.identifier) for row in db.scalars(select(CompanyBoard))}
    added = 0
    for entry in _seed_entries():
        ats, identifier = entry.get("ats"), entry.get("identifier")
        if entry["company"].lower() in known or (ats and (ats, identifier) in boards):
            continue
        db.add(
            CompanyBoard(
                company=entry["company"],
                careers_url=entry.get("careers_url") or page_of(ats or "", identifier or ""),
                ats=ats,
                identifier=identifier,
                sector=entry.get("sector", ""),
                note=entry.get("note", ""),
                enabled=ats is not None,
                status="unverified" if ats else "watchlist",
                published_jobs=0,
                relevant_jobs=0,
            )
        )
        added += 1
    try:
        db.commit()
    except IntegrityError:
        # The backend and the worker start at the same time; the other one was faster.
        db.rollback()
        return 0
    if added:
        logger.info("Company directory: %d employers added", added)
    return added


def page_of(ats: str, identifier: str) -> str:
    """The public page of a board."""
    return _CLASSES[ats].board_page.format(identifier)


def prepare(db: Session, provider: AtsProvider) -> bool:
    """Give a provider the boards to read. False if there are none."""
    key = provider.info.key
    rows = db.scalars(
        select(CompanyBoard)
        .where(
            CompanyBoard.ats == key,
            CompanyBoard.enabled.is_(True),
            CompanyBoard.status != "not_found",
        )
        # Those that waited longest come first, in case a run ends early.
        .order_by(CompanyBoard.last_checked_at.is_not(None), CompanyBoard.last_checked_at)
    )
    provider.boards = [Board(row.identifier or "", row.company, row.careers_url) for row in rows]
    provider.known = {
        row.external_id: row.published_at
        for row in db.execute(
            select(JobSource.external_id, JobSource.published_at).where(
                JobSource.provider == key, JobSource.is_active.is_(True)
            )
        )
    }
    return bool(provider.boards)


def verify(
    settings: Settings, board: CompanyBoard, transport: httpx.BaseTransport | None = None
) -> None:
    """Ask the ATS whether the board exists and record the answer. Does not commit."""
    assert board.ats and board.identifier
    provider = _CLASSES[board.ats](settings)
    now = utcnow()
    board.last_checked_at = now
    with ProviderClient(settings, transport=transport, max_retries=1) as client:
        try:
            board.published_jobs = provider.count_published(
                client, Board(board.identifier, board.company, board.careers_url)
            )
        except ProviderError as exc:
            board.status = "not_found" if exc.kind == "not_found" else "failing"
            board.error = str(exc)
        else:
            board.status, board.error, board.verified_at = "active", None, now


def add(
    db: Session,
    settings: Settings,
    *,
    company: str,
    ats: str,
    identifier: str,
    careers_url: str = "",
    sector: str = "",
    transport: httpx.BaseTransport | None = None,
) -> CompanyBoard:
    """Add an employer after checking that its board really exists."""
    if ats not in _CLASSES:
        raise UnprocessableError(f"Unknown system. Supported: {', '.join(_CLASSES)}.")
    if not IDENTIFIER.fullmatch(identifier):
        raise UnprocessableError("The board identifier contains characters that are not allowed.")
    try:
        careers_url = safe_external_url(careers_url) if careers_url else page_of(ats, identifier)
    except ValueError as exc:
        raise UnprocessableError(f"Careers page: {exc}.") from exc
    existing = db.scalar(
        select(CompanyBoard).where(
            or_(
                CompanyBoard.company == company,
                (CompanyBoard.ats == ats) & (CompanyBoard.identifier == identifier),
            )
        )
    )
    if existing is not None and existing.ats is not None:
        raise ConflictError("This employer or board is already in the directory.")
    board = existing or CompanyBoard(company=company, published_jobs=0, relevant_jobs=0, note="")
    board.ats, board.identifier, board.careers_url = ats, identifier, careers_url
    board.sector, board.enabled = sector or board.sector or "", True
    verify(settings, board, transport)
    if board.status != "active":
        db.rollback()
        raise UnprocessableError(f"The board could not be verified. {board.error or ''}".strip())
    db.add(board)
    db.commit()
    return board
