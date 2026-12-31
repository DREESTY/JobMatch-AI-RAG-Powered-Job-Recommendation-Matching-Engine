"""Hybrid job retrieval that keeps its indexes in step with the database."""

import logging
import threading
from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import new_session
from app.models import Job
from app.rag.documents import job_keyword_text, job_passages
from app.rag.embeddings import EmbeddingService, Vectors, get_embedding_service
from app.rag.hybrid_search import Ranking, reciprocal_rank_fusion, weighted_fusion
from app.rag.keyword_index import BM25Index
from app.rag.vector_store import JobVectorStore

logger = logging.getLogger(__name__)

_EMBED_BATCH = 64
_SAVE_EVERY = 8  # batches
# More than this many changes are left to the background thread by a request.
_MAX_IN_REQUEST = 8


@dataclass(frozen=True)
class RetrievalResult:
    semantic: Ranking
    keyword: Ranking
    fused: Ranking


class JobRetriever:
    def __init__(self, settings: Settings, embeddings: EmbeddingService):
        self._settings = settings
        self.embeddings = embeddings
        self.vectors = JobVectorStore(settings.index_dir, embeddings.name)
        self._keywords = BM25Index({})
        self._keyword_hashes: dict[int, str] = {}
        self._sync_lock = threading.Lock()

    def sync(self, db: Session, *, wait: bool = True, job_id: int | None = None) -> int:
        """Index new or changed jobs and drop deleted ones. Returns the job count.

        The database is the source of truth. Comparing content hashes is cheap, so this
        runs before every retrieval; jobs added by another process or a lost index file
        therefore repair themselves.

        With ``wait=False``, a request does not queue behind another thread that is
        embedding a large import, and does not start with one itself. It works with the
        jobs indexed so far, while the background thread adds the others. ``job_id`` names a
        job that the caller needs; here all jobs are indexed anyway.
        """
        if not self._sync_lock.acquire(blocking=wait):
            return len(self.vectors.job_hashes)
        try:
            current = {
                row.id: row.content_hash for row in db.execute(select(Job.id, Job.content_hash))
            }
            indexed = self.vectors.job_hashes
            removed = [job_id for job_id in indexed if job_id not in current]
            changed = [job_id for job_id, value in current.items() if indexed.get(job_id) != value]
            if not wait and len(changed) > _MAX_IN_REQUEST:
                return len(indexed)
            if removed:
                self.vectors.remove_jobs(removed)
            # Takes a moment, while embedding a first import takes minutes.
            if self._keyword_hashes != current:
                self._keywords = BM25Index(
                    {j.id: job_keyword_text(j) for j in db.scalars(select(Job))}
                )
                self._keyword_hashes = current
            for start in range(0, len(changed), _EMBED_BATCH):
                batch = changed[start : start + _EMBED_BATCH]
                self._embed_jobs(list(db.scalars(select(Job).where(Job.id.in_(batch)))))
                if start and start % (_EMBED_BATCH * _SAVE_EVERY) == 0:
                    self.vectors.save()  # an interrupted import continues from here
            if removed or changed:
                self.vectors.save()
                logger.info("Job index: %d updated, %d removed", len(changed), len(removed))
            return len(current)
        finally:
            self._sync_lock.release()

    def sync_in_background(self, db: Session) -> None:
        self.sync(db)

    def sync_all(self, db: Session) -> int:
        return self.sync(db)

    def reset(self) -> None:
        """Forget everything, so that the next synchronisation starts from scratch."""
        for name in ("jobs.faiss", "jobs.json"):
            (self._settings.index_dir / name).unlink(missing_ok=True)
        self.vectors = JobVectorStore(self._settings.index_dir, self.embeddings.name)

    def size(self) -> tuple[int, int]:
        """Indexed jobs and passages."""
        return len(self.vectors.job_hashes), self.vectors.passage_count

    def job_vectors(self, job_ids: Collection[int]) -> dict[int, Vectors]:
        return {job_id: self.vectors.job_vectors(job_id)[1] for job_id in job_ids}

    def indexed(self, jobs: dict[int, str]) -> dict[int, str]:
        """Those of the given jobs whose current content is searchable."""
        known = self.vectors.job_hashes
        return {job_id: value for job_id, value in jobs.items() if known.get(job_id) == value}

    def _embed_jobs(self, jobs: list[Job]) -> None:
        passages = {job.id: job_passages(job) for job in jobs}
        vectors = self.embeddings.embed([p.text for job in jobs for p in passages[job.id]])
        offset = 0
        for job in jobs:
            own = passages[job.id]
            self.vectors.replace_job(
                job.id,
                job.content_hash,
                [(p.section, p.text) for p in own],
                vectors[offset : offset + len(own)],
            )
            offset += len(own)

    def retrieve(
        self,
        query_vectors: Vectors,
        keyword_query: str,
        allowed_job_ids: Collection[int],
        limit: int | None = None,
    ) -> RetrievalResult:
        settings = self._settings
        limit = limit or settings.retrieval_candidates
        semantic = self._semantic(query_vectors, allowed_job_ids, limit)
        keyword = self._keyword(keyword_query, allowed_job_ids, limit)
        weights = (settings.semantic_weight, settings.keyword_weight)
        if settings.hybrid_strategy == "weighted":
            fused = weighted_fusion(semantic, keyword, *weights)
        else:
            fused = reciprocal_rank_fusion(semantic, keyword, *weights, k=settings.rrf_k)
        return RetrievalResult(semantic, keyword, fused[:limit])

    def _semantic(self, queries: Vectors, allowed: Collection[int], limit: int) -> Ranking:
        return self.vectors.search_jobs(queries, allowed, limit)

    def _keyword(self, query: str, allowed: Collection[int], limit: int) -> Ranking:
        return self._keywords.search(query, allowed, limit)


@lru_cache
def get_retriever() -> JobRetriever:
    settings = get_settings()
    if settings.index_backend == "database":
        from app.rag.database_index import DatabaseRetriever

        return DatabaseRetriever(settings, get_embedding_service(), new_session)
    return JobRetriever(settings, get_embedding_service())
