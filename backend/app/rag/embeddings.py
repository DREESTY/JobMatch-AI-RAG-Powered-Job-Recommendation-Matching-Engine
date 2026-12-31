"""Embedding providers behind LangChain's `Embeddings` interface."""

import hashlib
import logging
import threading
import time
from functools import lru_cache
from itertools import pairwise

import numpy as np
from langchain_core.embeddings import Embeddings
from numpy.typing import NDArray

from app.core.config import Settings, get_settings
from app.utils.skills import extract_skills
from app.utils.text import tokenize

logger = logging.getLogger(__name__)

Vectors = NDArray[np.float32]

# Texts per turn at the model, so that a search never waits for a whole import.
_TURN = 16

# Measured on a sample catalogue: median 0.25 for an unrelated profile, 0.7-0.8 for the best
# fits; nonsense queries stay below 0.17.
_MINILM_RANGE = ((0.25, 0.75), 0.20)


class HashingEmbeddings(Embeddings):
    """Deterministic feature hashing of words, word pairs and canonical skills.

    A lightweight stand-in when the transformer model cannot be used (tests, very
    small servers). It measures lexical overlap only and does not understand synonyms
    beyond the skill taxonomy.
    """

    def __init__(self, dimensions: int = 512):
        self.dimensions = dimensions

    def embed_query(self, text: str) -> list[float]:
        words = tokenize(text)
        features = [
            *words,
            *(f"{a} {b}" for a, b in pairwise(words)),
            *(f"skill:{skill}" for skill in extract_skills(text) for _ in range(2)),
        ]
        vector = np.zeros(self.dimensions, dtype=np.float32)
        for feature in features:
            digest = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest())
            vector[digest % self.dimensions] += 1 if digest >> 63 else -1
        return vector.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


class EmbeddingService:
    """Produces L2-normalised vectors, so an inner product is a cosine similarity."""

    def __init__(
        self,
        model: Embeddings,
        name: str,
        similarity_range: tuple[float, float],
        min_query_similarity: float = 0.1,
    ):
        self._model = model
        self.name = name
        # Typical cosine similarity of a resume to unrelated and to ideal jobs. Spreads
        # similarities over 0-1 for ranking. A heuristic, not a calibrated probability.
        self.similarity_range = similarity_range
        # Below this, a job has nothing to do with a short search query.
        self.min_query_similarity = min_query_similarity
        self._lock = threading.Lock()

    @property
    def is_semantic(self) -> bool:
        return not isinstance(self._model, HashingEmbeddings)

    def embed(self, texts: list[str]) -> Vectors:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        # The model pads the texts of a turn to the longest one, so similar lengths go together.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        parts: list[list[float]] = []
        for start in range(0, len(texts), _TURN):
            if start:
                time.sleep(0.002)  # locks are not fair; this lets waiting threads go first
            with self._lock:
                turn = order[start : start + _TURN]
                parts += self._model.embed_documents([texts[i] for i in turn])
        vectors = np.empty((len(parts), len(parts[0])), dtype=np.float32)
        vectors[order] = np.asarray(parts, dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1, norms)

    def scale_similarity(self, cosine: float) -> float:
        low, high = self.similarity_range
        return float(np.clip((cosine - low) / (high - low), 0, 1))


def _load_transformer(name: str) -> Embeddings:
    from langchain_huggingface import HuggingFaceEmbeddings

    try:
        # The local cache first: otherwise every start waits for a version check online.
        return HuggingFaceEmbeddings(model_name=name, model_kwargs={"local_files_only": True})
    except Exception:
        logger.info("Embedding model %s is not cached yet; downloading it", name)
        return HuggingFaceEmbeddings(model_name=name)


def build_embedding_service(settings: Settings) -> EmbeddingService:
    if settings.embedding_provider == "onnx":
        from app.rag.onnx_model import MODEL, OnnxEmbeddings

        # No silent replacement: other vectors would invalidate the shared index.
        onnx = OnnxEmbeddings(settings.onnx_dir, settings.embedding_threads)
        return EmbeddingService(onnx, MODEL, *_MINILM_RANGE)
    if settings.embedding_provider == "sentence-transformers":
        try:
            model = _load_transformer(settings.embedding_model)
            return EmbeddingService(model, settings.embedding_model, *_MINILM_RANGE)
        except Exception:  # missing package, failed download, not enough memory...
            # Keep matching available. /api/health reports the active model.
            logger.exception("Embedding model failed to load; using lexical hashing instead")
    return EmbeddingService(HashingEmbeddings(), "hashing-512", (0.02, 0.45))


@lru_cache
def get_embedding_service() -> EmbeddingService:
    return build_embedding_service(get_settings())
