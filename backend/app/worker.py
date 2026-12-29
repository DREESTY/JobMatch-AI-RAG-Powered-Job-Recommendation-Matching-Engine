"""Background worker that keeps the job catalogue current.

python -m app.worker

It only writes to the database. The API notices new jobs and updates its own index. The
process exits with an error after repeated failures, so that its supervisor (Docker,
Render) restarts it instead of leaving a silent, broken loop.
"""

import logging
import signal
import sys
import threading
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import new_session
from app.jobs.link_check import check_links
from app.jobs.scheduler import run_due
from app.models import utcnow

logger = logging.getLogger(__name__)

POLL_SECONDS = 60
MAX_FAILURES = 5
# Touched before and after every round; the container health check looks at its age.
HEARTBEAT = Path("/tmp/worker-heartbeat")  # noqa: S108


def _report_alive() -> None:
    HEARTBEAT.parent.mkdir(parents=True, exist_ok=True)
    HEARTBEAT.touch()


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.job_sync_enabled:
        logger.info("JOB_SYNC_ENABLED is false: nothing to do")
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    failures = 0
    while not stop.is_set():
        try:
            if settings.job_sync_enabled:
                with new_session() as db:
                    db.connection()  # fails here if the database is unreachable
                _report_alive()  # the first round reads every source and takes minutes
                run_due(new_session, settings)
                if settings.job_link_checks_enabled:
                    with new_session() as db:
                        check_links(db, utcnow())
            _report_alive()
            failures = 0
        except Exception as exc:
            failures += 1
            logger.error("Round failed (%s), %d in a row", type(exc).__name__, failures)
            if failures >= MAX_FAILURES:
                return 1
        stop.wait(POLL_SECONDS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
