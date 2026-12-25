"""Manage the shared job catalogue.

python -m app.cli seed                     load the synthetic demo jobs
python -m app.cli ingest jobs.csv          import a CSV file for all users
python -m app.cli fetch --query python     import from the Arbeitnow API for all users
python -m app.cli reindex                  rebuild the vector index from scratch
"""

import argparse
import sys
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.database.migrations import upgrade_database
from app.database.session import new_session
from app.jobs.ingestion import ARBEITNOW_SOURCE, fetch_arbeitnow, parse_csv
from app.rag.retriever import get_retriever
from app.services import job_service


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Manage shared jobs")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="load the synthetic demo jobs")
    ingest = commands.add_parser("ingest", help="import a CSV file")
    ingest.add_argument("file", type=Path)
    fetch = commands.add_parser("fetch", help="import from the Arbeitnow API")
    fetch.add_argument("--query", default="")
    fetch.add_argument("--limit", type=int, default=50)
    commands.add_parser("reindex", help="rebuild the vector index")
    options = parser.parse_args(arguments)

    settings = get_settings()
    configure_logging(settings.log_level)
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database()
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
                if options.command == "ingest":
                    parsed = parse_csv(options.file.read_bytes())
                    records, errors, source = parsed.jobs, parsed.errors, "CSV import"
                else:
                    records = fetch_arbeitnow(options.query, options.limit)
                    errors, source = [], ARBEITNOW_SOURCE
                result, _ = job_service.ingest(
                    db, retriever, records, source=source, owner_id=None, errors=errors
                )
                print(f"Added {result.created} jobs, skipped {result.duplicates} duplicates")
                for error in result.errors:
                    print(f"  line {error.row}: {error.message}", file=sys.stderr)
    except (AppError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
