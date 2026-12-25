"""FAISS index over job passages, persisted to disk."""

import json
import logging
import os
import threading
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np

from app.rag.embeddings import Vectors

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexedPassage:
    job_id: int
    section: str
    text: str


class JobVectorStore:
    """Exact inner-product search over normalised vectors.

    A flat index is exact and fast enough for tens of thousands of passages. Each job
    owns several passages; ``job_hashes`` records which content version is indexed so
    that callers only need to re-embed what changed.
    """

    def __init__(self, directory: Path, model_name: str):
        self._index_path = directory / "jobs.faiss"
        self._meta_path = directory / "jobs.json"
        self._model_name = model_name
        self._lock = threading.RLock()
        self._index: faiss.IndexIDMap2 | None = None
        self._passages: dict[int, IndexedPassage] = {}
        self._job_passages: dict[int, list[int]] = {}
        self.job_hashes: dict[int, str] = {}
        self._next_id = 0
        self._load()

    @property
    def passage_count(self) -> int:
        return len(self._passages)

    def replace_job(
        self, job_id: int, content_hash: str, passages: list[tuple[str, str]], vectors: Vectors
    ) -> None:
        if len(passages) != len(vectors):
            raise ValueError("Each passage needs exactly one vector")
        with self._lock:
            self.remove_jobs([job_id])
            if self._index is None:
                self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(vectors.shape[1]))
            ids = np.arange(self._next_id, self._next_id + len(passages), dtype=np.int64)
            self._next_id += len(passages)
            self._index.add_with_ids(vectors, ids)
            for passage_id, (section, text) in zip(ids.tolist(), passages, strict=True):
                self._passages[passage_id] = IndexedPassage(job_id, section, text)
            self._job_passages[job_id] = ids.tolist()
            self.job_hashes[job_id] = content_hash

    def remove_jobs(self, job_ids: Collection[int]) -> None:
        with self._lock:
            stale = [pid for job_id in job_ids for pid in self._job_passages.pop(job_id, [])]
            for job_id in job_ids:
                self.job_hashes.pop(job_id, None)
            if stale and self._index is not None:
                self._index.remove_ids(np.array(stale, dtype=np.int64))
                for passage_id in stale:
                    del self._passages[passage_id]

    def search_jobs(
        self, queries: Vectors, allowed_job_ids: Collection[int], limit: int
    ) -> list[tuple[int, float]]:
        """Best jobs by their closest passage to any query vector, highest first."""
        with self._lock:
            allowed = [pid for job in allowed_job_ids for pid in self._job_passages.get(job, [])]
            if self._index is None or not allowed or len(queries) == 0:
                return []
            selector = faiss.IDSelectorBatch(np.array(allowed, dtype=np.int64))
            # Several passages may belong to one job, so fetch more than `limit`.
            similarities, ids = self._index.search(
                queries,
                min(limit * 5, len(allowed)),
                params=faiss.SearchParameters(sel=selector),
            )
            best: dict[int, float] = {}
            for similarity, passage_id in zip(similarities.ravel(), ids.ravel(), strict=True):
                if passage_id >= 0:
                    job_id = self._passages[int(passage_id)].job_id
                    best[job_id] = max(best.get(job_id, -1.0), float(similarity))
        return sorted(best.items(), key=lambda item: (-item[1], item[0]))[:limit]

    def job_vectors(self, job_id: int) -> tuple[list[IndexedPassage], Vectors]:
        with self._lock:
            ids = self._job_passages.get(job_id, [])
            if self._index is None or not ids:
                return [], np.zeros((0, 0), dtype=np.float32)
            vectors = np.stack([self._index.reconstruct(pid) for pid in ids])
            return [self._passages[pid] for pid in ids], vectors

    def save(self) -> None:
        with self._lock:
            if self._index is None:
                return
            self._index_path.parent.mkdir(parents=True, exist_ok=True)
            meta = {
                "model": self._model_name,
                "next_id": self._next_id,
                "job_hashes": self.job_hashes,
                "passages": {
                    pid: [p.job_id, p.section, p.text] for pid, p in self._passages.items()
                },
            }
            # Bytes via Python, because FAISS cannot open non-ASCII paths on Windows.
            # Written beside the target, then renamed, so a crash cannot truncate it.
            index_bytes = faiss.serialize_index(self._index).tobytes()
            for path, data in (
                (self._index_path, index_bytes),
                (self._meta_path, json.dumps(meta, ensure_ascii=False).encode()),
            ):
                temporary = path.with_suffix(f"{path.suffix}.tmp")
                temporary.write_bytes(data)
                os.replace(temporary, path)

    def _load(self) -> None:
        if not (self._index_path.exists() and self._meta_path.exists()):
            return
        try:
            meta = json.loads(self._meta_path.read_text(encoding="utf-8"))
            if meta["model"] != self._model_name:
                logger.info("Embedding model changed; the job index will be rebuilt")
                return
            index = faiss.deserialize_index(
                np.frombuffer(self._index_path.read_bytes(), dtype=np.uint8)
            )
            passages = {
                int(pid): IndexedPassage(*fields) for pid, fields in meta["passages"].items()
            }
            if not isinstance(index, faiss.IndexIDMap2) or index.ntotal != len(passages):
                raise ValueError("index and metadata disagree")
        except Exception as exc:  # a damaged index is rebuilt from the database
            logger.warning("Ignoring unreadable job index (%s)", exc)
            return
        self._index = index
        self._passages = passages
        self._next_id = meta["next_id"]
        self.job_hashes = {int(job_id): value for job_id, value in meta["job_hashes"].items()}
        for passage_id, passage in passages.items():
            self._job_passages.setdefault(passage.job_id, []).append(passage_id)
