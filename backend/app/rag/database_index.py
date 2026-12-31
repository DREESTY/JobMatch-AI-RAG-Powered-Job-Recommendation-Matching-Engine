"""Search indexes inside PostgreSQL, for servers that cannot hold them in memory.

The same retrieval as in ``retriever``: exact inner products over the passages, and BM25 with
the same formula. PostgreSQL calculates both, so a server starts at once, needs little
memory, and several processes share one index. Needs the extension pgvector.

The tables only contain derived data, like the index files, so they are not part of the
migrations. Dropping them is safe; the worker then fills them again.
"""

import logging
import threading
from collections import Counter
from collections.abc import Callable, Collection

import numpy as np
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Job
from app.rag.documents import job_keyword_text, job_passages
from app.rag.embeddings import EmbeddingService, Vectors
from app.rag.hybrid_search import Ranking
from app.rag.keyword_index import K1, B
from app.rag.retriever import JobRetriever
from app.utils.text import tokenize

logger = logging.getLogger(__name__)

_BATCH = 32
# Jobs that one request may embed while the user waits.
_IN_REQUEST = 8
# Jobs that a web server embeds per round in the background.
_IN_BACKGROUND = 64
# More new shared jobs than this come from a synchronisation, and its worker indexes them.
_LEAVE_TO_WORKER = 40

_SCHEMA = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    """CREATE TABLE IF NOT EXISTS job_search_index (
        job_id integer PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
        content_hash varchar(64) NOT NULL,
        model varchar(200) NOT NULL,
        length integer NOT NULL,
        terms text[] NOT NULL,
        counts smallint[] NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS job_passage_vectors (
        job_id integer NOT NULL REFERENCES job_search_index (job_id) ON DELETE CASCADE,
        position smallint NOT NULL,
        embedding halfvec NOT NULL,
        PRIMARY KEY (job_id, position)
    )""",
    # No policies: only the owner of the tables, which is this application, can read them.
    "ALTER TABLE job_search_index ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE job_passage_vectors ENABLE ROW LEVEL SECURITY",
)

_PENDING = text(
    """
    SELECT j.id, j.owner_id FROM jobs j
    LEFT JOIN job_search_index s
        ON s.job_id = j.id AND s.content_hash = j.content_hash AND s.model = :model
    WHERE s.job_id IS NULL
    ORDER BY j.owner_id IS NULL, j.id DESC
    """
)

# Every job counts with its passage that is closest to any of the query vectors.
_SEMANTIC = text(
    """
    SELECT p.job_id, max(-(p.embedding <#> q.vector)) AS similarity
    FROM job_passage_vectors p
    CROSS JOIN unnest(CAST(CAST(:queries AS text[]) AS halfvec[])) AS q (vector)
    WHERE p.job_id = ANY (CAST(:allowed AS integer[]))
    GROUP BY p.job_id
    ORDER BY similarity DESC, p.job_id
    LIMIT :limit
    """
)

_KEYWORD = text(
    """
    WITH totals AS (
        SELECT count(*) AS documents, greatest(avg(length), 1) AS average FROM job_search_index
    ), hits AS MATERIALIZED (
        SELECT s.job_id, s.length, t.term, t.frequency
        FROM job_search_index s, unnest(s.terms, s.counts) AS t (term, frequency)
        WHERE t.term = ANY (CAST(:terms AS text[]))
    ), weights AS (
        SELECT term, ln(1 + (max(documents) - count(*) + 0.5) / (count(*) + 0.5)) AS idf
        FROM hits, totals GROUP BY term
    )
    SELECT h.job_id, CAST(sum(
        w.idf * h.frequency * (:k1 + 1)
        / (h.frequency + :k1 * (1 - :b + :b * h.length / totals.average))
    ) AS double precision) AS score
    FROM hits h JOIN weights w USING (term), totals
    WHERE h.job_id = ANY (CAST(:allowed AS integer[]))
    GROUP BY h.job_id
    ORDER BY score DESC, h.job_id
    LIMIT :limit
    """
)


class DatabaseRetriever(JobRetriever):
    def __init__(
        self,
        settings: Settings,
        embeddings: EmbeddingService,
        session_factory: Callable[[], Session],
    ):
        self._settings = settings
        self.embeddings = embeddings
        self._sessions = session_factory
        self._sync_lock = threading.Lock()
        with session_factory() as db:
            # Altering a table waits for everybody who uses it, so only do it when necessary.
            if db.scalar(text("SELECT to_regclass('job_passage_vectors')")) is None:
                for statement in _SCHEMA:
                    db.execute(text(statement))
                db.commit()

    # --- Keeping the index up to date -------------------------------------------------

    def sync(self, db: Session, *, wait: bool = True, job_id: int | None = None) -> int:
        """Index a few new jobs, so that a user finds an own import at once."""
        if self._sync_lock.acquire(blocking=wait):
            try:
                pending = self._light_work(db)
                if job_id is not None and job_id not in pending[:_IN_REQUEST]:
                    pending.insert(0, job_id)
                self._index(db, pending[:_IN_REQUEST])
            finally:
                self._sync_lock.release()
        return self.size()[0]

    def sync_in_background(self, db: Session) -> None:
        with self._sync_lock:
            self._index(db, self._light_work(db)[:_IN_BACKGROUND])

    def sync_all(self, db: Session) -> int:
        """Everything. For the worker, which has the processor time for it."""
        with self._sync_lock:
            pending = [row.id for row in self._pending(db)]
            self._index(db, pending)
        if pending:
            logger.info("Job index: %d updated", len(pending))
        return self.size()[0]

    def reset(self) -> None:
        with self._sessions() as db:
            db.execute(text("DELETE FROM job_search_index"))
            db.commit()

    def indexed(self, jobs: dict[int, str]) -> dict[int, str]:
        with self._sessions() as db:
            pending = {row.id for row in self._pending(db)}
        return {job_id: value for job_id, value in jobs.items() if job_id not in pending}

    def size(self) -> tuple[int, int]:
        with self._sessions() as db:
            jobs = db.scalar(text("SELECT count(*) FROM job_search_index"))
            # The planner's estimate: counting all passages would make every health check slow.
            passages = db.scalar(
                text("SELECT reltuples FROM pg_class WHERE oid = 'job_passage_vectors'::regclass")
            )
        return int(jobs or 0), max(int(passages or 0), 0)

    def _pending(self, db: Session):  # type: ignore[no-untyped-def]
        return db.execute(_PENDING, {"model": self.embeddings.name}).all()

    def _light_work(self, db: Session) -> list[int]:
        rows = self._pending(db)
        own = [row.id for row in rows if row.owner_id is not None]
        shared = [row.id for row in rows if row.owner_id is None]
        return own + (shared if len(shared) <= _LEAVE_TO_WORKER else [])

    def _index(self, db: Session, job_ids: list[int]) -> None:
        for start in range(0, len(job_ids), _BATCH):
            batch = job_ids[start : start + _BATCH]
            jobs = db.query(Job).filter(Job.id.in_(batch)).all()
            db.commit()  # embedding takes a while; an open transaction would block migrations
            passages = {job.id: job_passages(job) for job in jobs}
            vectors = self.embeddings.embed([p.text for job in jobs for p in passages[job.id]])
            offset = 0
            for job in jobs:
                count = len(passages[job.id])
                self._store(job, vectors[offset : offset + count])
                offset += count

    def _store(self, job: Job, vectors: Vectors) -> None:
        frequencies = Counter(tokenize(job_keyword_text(job)))
        with self._sessions() as db:
            try:
                # Also locks the row, so two processes cannot mix their passages.
                db.execute(
                    text(
                        "INSERT INTO job_search_index VALUES (:id, :hash, :model, :length, "
                        "CAST(:terms AS text[]), CAST(:counts AS smallint[])) "
                        "ON CONFLICT (job_id) DO UPDATE SET content_hash = excluded.content_hash, "
                        "model = excluded.model, length = excluded.length, "
                        "terms = excluded.terms, counts = excluded.counts"
                    ),
                    {
                        "id": job.id,
                        "hash": job.content_hash,
                        "model": self.embeddings.name,
                        "length": sum(frequencies.values()),
                        "terms": list(frequencies),
                        "counts": [min(count, 32767) for count in frequencies.values()],
                    },
                )
                db.execute(
                    text("DELETE FROM job_passage_vectors WHERE job_id = :id"), {"id": job.id}
                )
                db.execute(
                    text(
                        "INSERT INTO job_passage_vectors SELECT :id, item.position, item.vector "
                        "FROM unnest(CAST(CAST(:vectors AS text[]) AS halfvec[])) "
                        "WITH ORDINALITY AS item (vector, position)"
                    ),
                    {"id": job.id, "vectors": _as_text(vectors)},
                )
                db.commit()
            except IntegrityError:  # deleted in the meantime
                db.rollback()

    # --- Searching --------------------------------------------------------------------

    def _semantic(self, queries: Vectors, allowed: Collection[int], limit: int) -> Ranking:
        if not allowed or len(queries) == 0:
            return []
        with self._sessions() as db:
            rows = db.execute(
                _SEMANTIC,
                {"queries": _as_text(queries), "allowed": list(allowed), "limit": limit},
            )
            return [(row.job_id, float(row.similarity)) for row in rows]

    def _keyword(self, query: str, allowed: Collection[int], limit: int) -> Ranking:
        terms = sorted(set(tokenize(query)))
        if not allowed or not terms:
            return []
        with self._sessions() as db:
            rows = db.execute(
                _KEYWORD,
                {"terms": terms, "allowed": list(allowed), "limit": limit, "k1": K1, "b": B},
            )
            return [(row.job_id, float(row.score)) for row in rows]

    def job_vectors(self, job_ids: Collection[int]) -> dict[int, Vectors]:
        """The passage vectors of several jobs, in half precision as they are stored."""
        if not job_ids:
            return {}
        found: dict[int, list[Vectors]] = {}
        with self._sessions() as db:
            rows = db.execute(
                text(
                    "SELECT job_id, halfvec_send(embedding) AS data FROM job_passage_vectors "
                    "WHERE job_id = ANY (CAST(:ids AS integer[])) ORDER BY job_id, position"
                ),
                {"ids": list(job_ids)},
            )
            for row in rows:
                # Two 16-bit header fields, then big-endian half precision numbers.
                vector = np.frombuffer(row.data, dtype=">f2", offset=4).astype(np.float32)
                found.setdefault(row.job_id, []).append(vector)
        return {job_id: np.stack(vectors) for job_id, vectors in found.items()}


def _as_text(vectors: Vectors) -> list[str]:
    return ["[" + ",".join(f"{value:.6g}" for value in vector) + "]" for vector in vectors.tolist()]
