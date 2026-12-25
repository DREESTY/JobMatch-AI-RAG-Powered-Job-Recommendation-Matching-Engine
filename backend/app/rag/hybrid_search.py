"""Fusion of the semantic and keyword result lists."""

from collections import defaultdict

Ranking = list[tuple[int, float]]


def reciprocal_rank_fusion(
    semantic: Ranking, keyword: Ranking, semantic_weight: float, keyword_weight: float, k: int = 60
) -> Ranking:
    """score(d) = sum over lists of weight / (k + rank of d in that list).

    Uses ranks only, so cosine similarities and BM25 scores need no common scale.
    """
    scores: dict[int, float] = defaultdict(float)
    for ranking, weight in ((semantic, semantic_weight), (keyword, keyword_weight)):
        if weight > 0:
            for rank, (item_id, _) in enumerate(ranking, start=1):
                scores[item_id] += weight / (k + rank)
    return _ordered(scores)


def weighted_fusion(
    semantic: Ranking, keyword: Ranking, semantic_weight: float, keyword_weight: float
) -> Ranking:
    """Weighted sum of min-max normalised scores."""
    scores: dict[int, float] = defaultdict(float)
    for ranking, weight in ((semantic, semantic_weight), (keyword, keyword_weight)):
        if not ranking or weight <= 0:
            continue
        values = [score for _, score in ranking]
        low, spread = min(values), max(values) - min(values)
        for item_id, score in ranking:
            scores[item_id] += weight * ((score - low) / spread if spread else 1.0)
    return _ordered(scores)


def _ordered(scores: dict[int, float]) -> Ranking:
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
