"""Manage the shared job catalogue.

python -m app.cli ingest jobs.csv          import a CSV file for all users
python -m app.cli sync                     synchronise all job providers now
python -m app.cli sync --due               only those that are due (for a cron job)
python -m app.cli sync --provider jobicy   only one provider
python -m app.cli work                     one round for a scheduler without a worker process:
                                           due providers, application links, search index
python -m app.cli companies list           show the company directory
python -m app.cli companies verify         check the boards of all employers
python -m app.cli companies add --company NAME --ats greenhouse --identifier ID
python -m app.cli outbox                   show the last email of a development server
python -m app.cli admin EMAIL              make a registered user an administrator
python -m app.cli reindex                  rebuild the vector index from scratch
"""

import argparse
import sys
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.database.migrations import upgrade_database
from app.database.session import new_session
from app.jobs import directory
from app.jobs.csv_import import parse_csv
from app.jobs.link_check import check_links
from app.jobs.maintenance import refresh_derived_fields
from app.jobs.providers import PROVIDER_CLASSES
from app.jobs.providers.ats import ATS_PROVIDER_CLASSES
from app.jobs.scheduler import run_due, run_selected
from app.models import utcnow
from app.rag.retriever import get_retriever
from app.repositories import catalogue, users
from app.services import catalogue_service, email_service, job_service

# Each checks a few links of different hosts.
_LINK_ROUNDS = 10


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Manage shared jobs")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="import a CSV file")
    ingest.add_argument("file", type=Path)
    sync = commands.add_parser("sync", help="import current jobs from the providers")
    sync.add_argument("--due", action="store_true", help="skip providers that are not due")
    sync.add_argument("--provider", choices=[cls.info.key for cls in PROVIDER_CLASSES])
    commands.add_parser("work", help="synchronise what is due, check links, update the index")
    admin = commands.add_parser("admin", help="grant or withdraw administrator rights")
    admin.add_argument("email")
    admin.add_argument("--revoke", action="store_true")
    companies = commands.add_parser("companies", help="manage the company directory")
    companies.add_argument("action", choices=["list", "verify", "add"])
    companies.add_argument("--company", default="")
    companies.add_argument("--ats", choices=[cls.info.key for cls in ATS_PROVIDER_CLASSES])
    companies.add_argument("--identifier", default="")
    companies.add_argument("--careers-url", default="")
    companies.add_argument("--sector", default="")
    commands.add_parser("outbox", help="show the last email of a development server")
    commands.add_parser("reindex", help="rebuild the vector index")
    options = parser.parse_args(arguments)

    settings = get_settings()
    configure_logging(settings.log_level)
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database()
    # These only touch the database, so they start without the embedding model.
    if options.command == "sync":
        return _synchronise(settings, options.due, options.provider)
    if options.command == "companies":
        return _companies(settings, options)
    if options.command == "outbox":
        return _show_last_email(settings)
    if options.command == "admin":
        return _set_admin(options.email, not options.revoke)
    if options.command == "reindex":
        get_retriever().reset()
    if options.command == "work":
        return _work(settings)

    retriever = get_retriever()
    try:
        with new_session() as db:
            if options.command == "reindex":
                print(f"Indexed {retriever.sync_all(db)} jobs")
            else:
                parsed = parse_csv(options.file.read_bytes())
                result, _ = job_service.ingest(
                    db,
                    retriever,
                    parsed.jobs,
                    source="CSV import",
                    owner_id=None,
                    errors=parsed.errors,
                )
                print(f"Added {result.created} jobs, skipped {result.duplicates} duplicates")
                for error in result.errors:
                    print(f"  line {error.row}: {error.message}", file=sys.stderr)
    except (AppError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


def _companies(settings: Settings, options: argparse.Namespace) -> int:
    with new_session() as db:
        directory.seed(db)
        if options.action == "add":
            if not (options.company and options.ats and options.identifier):
                print("Error: --company, --ats and --identifier are required", file=sys.stderr)
                return 1
            try:
                board = directory.add(
                    db,
                    settings,
                    company=options.company,
                    ats=options.ats,
                    identifier=options.identifier,
                    careers_url=options.careers_url,
                    sector=options.sector,
                )
            except AppError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            print(f"Added {board.company}: {board.published_jobs} published vacancies")
            return 0
        boards = catalogue.list_boards(db)
        for board in boards:
            if options.action == "verify" and board.ats:
                directory.verify(settings, board)
                db.commit()
            source = f"{board.ats}/{board.identifier}" if board.ats else board.careers_url
            print(
                f"{board.company:<32} {board.status:<11} {board.published_jobs:>5} published "
                f"{board.relevant_jobs:>4} imported  {source}"
                + (f"  {board.error}" if board.error else "")
            )
    return 0


def _show_last_email(settings: Settings) -> int:
    message = email_service.last_in_outbox(settings)
    print(message or "No email has been written on this server")
    return 0


def _synchronise(settings: Settings, only_due: bool, provider: str | None) -> int:
    with new_session() as db:
        directory.seed(db)
        refresh_derived_fields(db)
    if only_due and provider is None:
        runs = run_due(new_session, settings)
    else:
        with new_session() as db:
            keys = catalogue_service.providers_to_sync(db, settings, provider, only_due)
        runs = run_selected(new_session, settings, keys)
    for run in runs:
        print(
            f"{run.provider}: {run.status}, {run.fetched} fetched, {run.created} new, "
            f"{run.updated} updated, {run.duplicates} duplicates, {run.deactivated} hidden"
            + (f" ({run.error})" if run.error else "")
        )
    if not runs:
        print("Nothing to synchronise: no provider is due, enabled and configured")
    # A cron job should report a problem only if no provider worked.
    return 1 if runs and all(run.status == "failed" for run in runs) else 0


def _work(settings: Settings) -> int:
    """What the worker does all the time, once. Safe to run while another round is running."""
    result = _synchronise(settings, True, None) if settings.job_sync_enabled else 0
    with new_session() as db:
        if settings.job_link_checks_enabled:
            broken = sum(check_links(db, utcnow()) for _ in range(_LINK_ROUNDS))
            print(f"Application links checked, {broken} newly broken")
        print(f"Search index: {get_retriever().sync_all(db)} jobs")
    return result


def _set_admin(email: str, is_admin: bool) -> int:
    with new_session() as db:
        user = users.get_by_email(db, email.strip().lower())
        if user is None:
            print("Error: no account uses this email address", file=sys.stderr)
            return 1
        user.is_admin = is_admin
        db.commit()
    print("Administrator rights granted" if is_admin else "Administrator rights withdrawn")
    return 0


if __name__ == "__main__":
    sys.exit(main())
