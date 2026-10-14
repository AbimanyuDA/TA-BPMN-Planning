"""How similar two activity names are, for the last tier of the matcher.

The planner uses SBERT embeddings. Exact and Jaro-Winkler scorers exist for experiment E1, which
compares the three the way Sungkono et al. (GSS 2023) compared string and semantic measures.
"""

from collections.abc import Sequence
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from app.embedding.base import Embedder

Scores = NDArray[np.float64]


class NameScorer(Protocol):
    def scores(self, old: Sequence[str], new: Sequence[str]) -> Scores:
        """A len(old) x len(new) matrix of similarities between 0 and 1."""
        ...


class EmbeddingScorer:
    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder

    def scores(self, old: Sequence[str], new: Sequence[str]) -> Scores:
        vectors = self._embedder.embed([*old, *new])
        return np.asarray(vectors[: len(old)] @ vectors[len(old) :].T, dtype=np.float64)


class ExactScorer:
    """1 for names equal after normalising case and spaces, else 0."""

    def scores(self, old: Sequence[str], new: Sequence[str]) -> Scores:
        return np.array([[float(_norm(a) == _norm(b)) for b in new] for a in old], dtype=np.float64)


class JaroWinklerScorer:
    def scores(self, old: Sequence[str], new: Sequence[str]) -> Scores:
        return np.array(
            [[jaro_winkler(_norm(a), _norm(b)) for b in new] for a in old], dtype=np.float64
        )


def jaro_winkler(a: str, b: str, prefix_scale: float = 0.1) -> float:
    """Jaro-Winkler similarity (Winkler 1990): Jaro, boosted for a shared prefix of up to four."""
    jaro = _jaro(a, b)
    prefix = 0
    for x, y in zip(a[:4], b[:4], strict=False):
        if x != y:
            break
        prefix += 1
    return jaro + prefix * prefix_scale * (1 - jaro)


def _jaro(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    window = max(max(len(a), len(b)) // 2 - 1, 0)
    used_b = [False] * len(b)
    matched_a = []
    for i, char in enumerate(a):
        for j in range(max(0, i - window), min(len(b), i + window + 1)):
            if not used_b[j] and b[j] == char:
                used_b[j] = True
                matched_a.append(char)
                break
    if not matched_a:
        return 0.0
    matched_b = [b[j] for j, used in enumerate(used_b) if used]
    transpositions = sum(x != y for x, y in zip(matched_a, matched_b, strict=True)) / 2
    m = len(matched_a)
    return (m / len(a) + m / len(b) + (m - transpositions) / m) / 3


def _norm(name: str) -> str:
    return " ".join(name.lower().split())
