from collections.abc import Sequence

import numpy as np

from app.bpmn.activity_graph import ActivityGraph, build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.diff.matcher import MatchSettings, match_activities
from app.embedding.base import EmbedderUnavailable, Vectors
from tests.bpmn_builder import bpmn


class FakeEmbedder:
    """Vectors are given per text; any other text gets its own axis, so it resembles nothing."""

    model_id = "fake"
    DIM = 64

    def __init__(self, vectors: dict[str, list[float]] | None = None) -> None:
        self._vectors = vectors or {}

    def embed(self, texts: Sequence[str]) -> Vectors:
        rows = []
        for index, text in enumerate(texts):
            vector = np.zeros(self.DIM, dtype=np.float32)
            given = self._vectors.get(text)
            if given is None:
                vector[self.DIM - 1 - index] = 1.0
            else:
                vector[: len(given)] = given
            rows.append(vector / np.linalg.norm(vector))
        return np.stack(rows)


def similar(a: str, b: str, score: float) -> dict[str, list[float]]:
    return {a: [1.0, 0.0], b: [score, float(np.sqrt(1 - score**2))]}


class BrokenEmbedder:
    model_id = "broken"

    def embed(self, texts: Sequence[str]) -> Vectors:
        raise EmbedderUnavailable("no model")


def graph(tasks: list[tuple[str, str]]) -> ActivityGraph:
    nodes = [(task_id, "userTask", name) for task_id, name in tasks]
    flows = list(zip([t[0] for t in tasks], [t[0] for t in tasks[1:]], strict=False))
    return build_activity_graph(parse_bpmn(bpmn(nodes, flows)).processes[0])


SETTINGS = MatchSettings(threshold=0.85, ambiguous_from=0.65)


def test_same_bpmn_id_matches_even_when_renamed() -> None:
    old = graph([("PUR-PR-003", "Review purchase request")])
    new = graph([("PUR-PR-003", "Approve purchase request")])

    result = match_activities(old, new, FakeEmbedder(), SETTINGS)

    assert [(p.old_key, p.new_key, p.method) for p in result.pairs] == [
        ("PUR-PR-003", "PUR-PR-003", "id")
    ]


def test_same_name_matches_across_different_ids() -> None:
    old = graph([("A", "Create  Purchase request.")])
    new = graph([("Activity_0x1", "create purchase request")])

    result = match_activities(old, new, FakeEmbedder(), SETTINGS)

    assert [(p.old_key, p.new_key, p.method) for p in result.pairs] == [
        ("A", "Activity_0x1", "name")
    ]


def test_semantic_match_above_threshold() -> None:
    old = graph([("A", "User makes a complaint")])
    new = graph([("B", "File a complaint")])
    embedder = FakeEmbedder(similar("User makes a complaint", "File a complaint", 0.9))

    result = match_activities(old, new, embedder, SETTINGS)

    (pair,) = result.pairs
    assert (pair.method, round(pair.score or 0, 2)) == ("semantic", 0.9)


def test_grey_zone_is_ambiguous_and_left_unmatched() -> None:
    # Measured with the real model: 0.754 for two different tasks.
    old = graph([("A", "Review purchase request")])
    new = graph([("B", "Approve purchase request")])
    embedder = FakeEmbedder(similar("Review purchase request", "Approve purchase request", 0.754))

    result = match_activities(old, new, embedder, SETTINGS)

    assert result.pairs == ()
    (candidate,) = result.ambiguous
    assert (candidate.old_key, candidate.new_key, round(candidate.score, 3)) == ("A", "B", 0.754)
    assert result.unmatched_old == ("A",) and result.unmatched_new == ("B",)


def test_user_confirmation_turns_an_ambiguous_pair_into_a_match() -> None:
    old = graph([("A", "Review purchase request")])
    new = graph([("B", "Approve purchase request")])
    embedder = FakeEmbedder(similar("Review purchase request", "Approve purchase request", 0.754))

    result = match_activities(old, new, embedder, SETTINGS, confirmed={"A": "B"})

    assert [(p.old_key, p.new_key, p.method) for p in result.pairs] == [("A", "B", "confirmed")]
    assert result.ambiguous == ()


def test_user_rejection_keeps_a_pair_apart_even_above_threshold() -> None:
    old = graph([("A", "Ship order")])
    new = graph([("B", "Ship orders")])
    embedder = FakeEmbedder(similar("Ship order", "Ship orders", 0.95))

    result = match_activities(old, new, embedder, SETTINGS, rejected={("A", "B")})

    assert result.pairs == ()
    assert result.unmatched_old == ("A",)


def test_assignment_maximises_the_total_instead_of_taking_each_best_greedily() -> None:
    # "Pay customer refund" is closest to "Pay vendor" (0.889), but "Pay supplier" needs it more
    # (0.90 vs 0.20 for its other option). One-to-one assignment pairs both; greedy would not.
    old = graph([("A", "Pay supplier"), ("B", "Pay customer refund")])
    new = graph([("X", "Pay vendor"), ("Y", "Refund customer")])
    embedder = FakeEmbedder(
        {
            "Pay supplier": [1.0, 0.0, 0.0],
            "Pay customer refund": [0.6, 0.8, 0.0],
            "Pay vendor": [0.9, 0.436, 0.0],
            "Refund customer": [0.2, 0.95, 0.24],
        }
    )

    result = match_activities(old, new, embedder, SETTINGS)

    assert {(p.old_key, p.new_key) for p in result.pairs} == {("A", "X"), ("B", "Y")}


def test_missing_model_falls_back_to_id_and_name_with_a_warning() -> None:
    old = graph([("A", "Ship"), ("B", "Invoice customer")])
    new = graph([("A", "Ship"), ("C", "Bill customer")])

    result = match_activities(old, new, BrokenEmbedder(), SETTINGS)

    assert [(p.old_key, p.method) for p in result.pairs] == [("A", "id")]
    assert any("semantic" in w.lower() for w in result.warnings)


def test_a_task_is_never_matched_with_an_event() -> None:
    old = build_activity_graph(
        parse_bpmn(bpmn([("E1", "endEvent", "Order shipped")], [])).processes[0]
    )
    new = graph([("T1", "Order shipped")])

    result = match_activities(old, new, FakeEmbedder(), SETTINGS)

    assert result.pairs == ()
