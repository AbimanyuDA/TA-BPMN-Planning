from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest

from app.embedding import fastembed_embedder
from app.embedding.base import EmbedderUnavailable
from app.embedding.fastembed_embedder import FastEmbedEmbedder


class CountingModel:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def embed(self, texts: list[str], batch_size: int = 256) -> Iterator[np.ndarray]:
        self.seen += texts
        return iter(np.eye(8, dtype=np.float32)[: len(texts)])


def test_vectors_are_cached_per_text(monkeypatch: pytest.MonkeyPatch) -> None:
    model = CountingModel()
    monkeypatch.setattr(fastembed_embedder, "_create_model", lambda *_: model)
    embedder = FastEmbedEmbedder()

    first = embedder.embed(["Approve", "Ship"])
    second = embedder.embed(["Ship", "Approve", "Pay"])

    assert model.seen == ["Approve", "Ship", "Pay"]
    assert np.array_equal(first[0], second[1])


def test_failed_load_is_not_retried_until_the_cooldown_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts: list[int] = []
    now = [0.0]

    def broken(*_: Any) -> Any:
        attempts.append(1)
        raise OSError("offline")

    monkeypatch.setattr(fastembed_embedder, "_create_model", broken)
    embedder = FastEmbedEmbedder(clock=lambda: now[0])

    for _ in range(3):
        with pytest.raises(EmbedderUnavailable):
            embedder.embed(["Approve"])
    now[0] = 61.0
    with pytest.raises(EmbedderUnavailable):
        embedder.embed(["Approve"])

    assert len(attempts) == 2
