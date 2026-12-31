"""BM25 keyword retrieval."""

import math
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping

from app.utils.text import tokenize

K1 = 1.5
B = 0.75


class BM25Index:
    """Okapi BM25 over an inverted index.

    Uses the always-positive IDF from Lucene. The classic formula turns negative for
    terms found in over half of the documents, which would penalise exact matches on
    common skills in small catalogues.
    """

    def __init__(self, documents: Mapping[int, str], k1: float = K1, b: float = B):
        self._k1 = k1
        self._b = b
        self._lengths: dict[int, int] = {}
        self._postings: dict[str, dict[int, int]] = defaultdict(dict)
        for document_id, text in documents.items():
            tokens = tokenize(text)
            self._lengths[document_id] = len(tokens)
            for token, frequency in Counter(tokens).items():
                self._postings[token][document_id] = frequency
        self._average_length = sum(self._lengths.values()) / max(len(self._lengths), 1) or 1.0

    def search(
        self, query: str, allowed_ids: Collection[int], limit: int
    ) -> list[tuple[int, float]]:
        """Documents sharing at least one term with the query, best first."""
        allowed = set(allowed_ids)
        scores: dict[int, float] = defaultdict(float)
        for token in set(tokenize(query)):
            postings = self._postings.get(token)
            if not postings:
                continue
            count = len(self._lengths)
            idf = math.log(1 + (count - len(postings) + 0.5) / (len(postings) + 0.5))
            for document_id, frequency in postings.items():
                if document_id in allowed:
                    length_norm = (
                        1 - self._b + self._b * (self._lengths[document_id] / self._average_length)
                    )
                    scores[document_id] += (
                        idf * frequency * (self._k1 + 1) / (frequency + self._k1 * length_norm)
                    )
        return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
