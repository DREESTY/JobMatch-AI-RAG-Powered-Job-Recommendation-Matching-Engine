"""Manage the shared job catalogue.

python -m app.cli seed                     load the synthetic demo jobs
python -m app.cli ingest jobs.csv          import a CSV file for all users
python -m app.cli sync                     synchronise all job providers now
python -m app.cli sync --due               only those that are due (for a cron job)
python -m app.cli sync --provider jobicy   only one provider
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
from app.jobs.csv_import import parse_csv
from app.jobs.providers import PROVIDER_CLASSES
from app.jobs.scheduler import run_due, run_selected
from app.rag.retriever import get_retriever
from app.repositories import users
from app.services import catalogue_service, job_service


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Manage shared jobs")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="load the synthetic demo jobs")
    ingest = commands.add_parser("ingest", help="import a CSV file")
    ingest.add_argument("file", type=Path)
    sync = commands.add_parser("sync", help="import current jobs from the providers")
    sync.add_argument("--due", action="store_true", help="skip providers that are not due")
    sync.add_argument("--provider", choices=[cls.info.key for cls in PROVIDER_CLASSES])
    admin = commands.add_parser("admin", help="grant or withdraw administrator rights")
    admin.add_argument("email")
    admin.add_argument("--revoke", action="store_true")
    commands.add_parser("reindex", help="rebuild the vector index")
    options = parser.parse_args(arguments)

    settings = get_settings()
    configure_logging(settings.log_level)
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database()
    # These only touch the database, so they start without the embedding model.
    if options.command == "sync":
        return _synchronise(settings, options.due, options.provider)
    if options.command == "admin":
        return _set_admin(options.email, not options.revoke)
    if options.command == "reindex":
        for name in ("jobs.faiss", "jobs.json"):
            (settings.index_dir / name).unlink(missing_ok=True)

    retriever = get_retriever()
    try:
        with new_session() as db:
            if options.command == "seed":
                print(f"Added {job_service.seed_demo_jobs(db, retriever)} demo jobs")
            elif options.command == "reindex":
                print(f"Indexed {retriever.sync(db)} jobs")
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


def _synchronise(settings: Settings, only_due: bool, provider: str | None) -> int:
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
