"""Embed new jobs in the background, so that no request has to wait for them.

This is only an optimisation. Every search also compares the index with the database,
so a job is found even if this thread should fail.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from app.rag.retriever import JobRetriever

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 20


@contextmanager
def index_updates(
    retriever: JobRetriever, session_factory: Callable[[], Session]
) -> Iterator[None]:
    stop = threading.Event()

    def work() -> None:
        while not stop.is_set():
            try:
                with session_factory() as db:
                    retriever.sync_in_background(db)
            except Exception as exc:
                logger.error("Index update failed (%s)", type(exc).__name__)
            stop.wait(INTERVAL_SECONDS)

    thread = threading.Thread(target=work, name="job-indexer", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=5)
