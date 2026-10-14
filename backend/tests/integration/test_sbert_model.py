"""Pins the behaviour of the real SBERT model that the matcher depends on."""

import pytest

from app.core.config import REPO_ROOT
from app.diff.matcher import MatchSettings, match_activities
from app.embedding.base import EmbedderUnavailable
from app.embedding.fastembed_embedder import PAPER_MODEL, FastEmbedEmbedder
from tests.unit.test_matcher import graph

pytestmark = pytest.mark.model


@pytest.fixture(scope="module")
def embedder() -> FastEmbedEmbedder:
    model = FastEmbedEmbedder(PAPER_MODEL, cache_dir=REPO_ROOT / "data" / "models")
    try:
        model.embed(["warm up"])
    except EmbedderUnavailable as exc:
        pytest.skip(str(exc))
    return model


def cosine(embedder: FastEmbedEmbedder, a: str, b: str) -> float:
    va, vb = embedder.embed([a, b])
    return float(va @ vb)


def test_paper_example_pair_is_close(embedder: FastEmbedEmbedder) -> None:
    # Table 4(b) of the GSS paper pairs these two labels.
    assert cosine(embedder, "User Makes a Complaint", "File a Complaint") > 0.8


def test_review_and_approve_land_in_the_grey_zone(embedder: FastEmbedEmbedder) -> None:
    old = graph([("A", "Review purchase request")])
    new = graph([("B", "Approve purchase request")])

    result = match_activities(old, new, embedder, MatchSettings())

    assert result.pairs == ()
    assert [(c.old_key, c.new_key) for c in result.ambiguous] == [("A", "B")]


def test_unrelated_tasks_stay_apart(embedder: FastEmbedEmbedder) -> None:
    assert cosine(embedder, "Approve purchase request", "Create goods receipt") < 0.65
