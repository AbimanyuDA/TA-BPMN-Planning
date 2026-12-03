"""Finds the common activities of two versions of a process (step one of Algorithm 1 in
Sungkono et al. 2026), in tiers that stop at the first that applies:

1. a pair the user confirmed,
2. the same BPMN element id (editors keep ids when a task is renamed),
3. the same normalised name,
4. SBERT cosine similarity (Sungkono et al. 2023), assigned one-to-one with the Hungarian method.

Scores between `ambiguous_from` and `threshold` are reported as ambiguous and left unmatched until a
person decides: a measured 0.754 between "Review" and "Approve purchase request" shows that one
cut-off would merge different tasks.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.bpmn.activity_graph import Activity, ActivityGraph
from app.diff.similarity import EmbeddingScorer, NameScorer
from app.embedding.base import Embedder, EmbedderUnavailable

MatchMethod = Literal["confirmed", "id", "name", "semantic", "structure"]


StackHandling = Literal["full", "generic"]


@dataclass(frozen=True)
class MatchSettings:
    threshold: float = 0.85
    ambiguous_from: float = 0.65
    # "generic" is the ablation used to evaluate stack handling: τ with no stack kind, so no
    # stack changes and no stack checklists (docs/metode-invisible-non-prime.md §8).
    stack_handling: StackHandling = "full"


@dataclass(frozen=True)
class MatchPair:
    old_key: str
    new_key: str
    method: MatchMethod
    score: float | None = None


@dataclass(frozen=True)
class AmbiguousPair:
    old_key: str
    new_key: str
    old_name: str
    new_name: str
    score: float
    basis: Literal["name", "place"] = "name"  # similar names, or the same place in the flow


@dataclass(frozen=True)
class Matching:
    pairs: tuple[MatchPair, ...]
    ambiguous: tuple[AmbiguousPair, ...]
    unmatched_old: tuple[str, ...]
    unmatched_new: tuple[str, ...]
    warnings: tuple[str, ...] = field(default=())

    @cached_property
    def _new_by_old(self) -> dict[str, str]:
        return {p.old_key: p.new_key for p in self.pairs}

    @cached_property
    def _old_by_new(self) -> dict[str, str]:
        return {p.new_key: p.old_key for p in self.pairs}

    def new_for(self, old_key: str) -> str | None:
        return self._new_by_old.get(old_key)

    def old_for(self, new_key: str) -> str | None:
        return self._old_by_new.get(new_key)


def normalise(name: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", name.casefold()).split())


def match_activities(
    old: ActivityGraph,
    new: ActivityGraph,
    embedder: Embedder | None,
    settings: MatchSettings,
    *,
    confirmed: Mapping[str, str] | None = None,
    rejected: Iterable[tuple[str, str]] = (),
    scorer: NameScorer | None = None,
) -> Matching:
    """`scorer` replaces the embedder for the last tier; only experiments set it."""
    state = _State(old, new, set(rejected))
    for old_key, new_key in (confirmed or {}).items():
        if old.has(old_key) and new.has(new_key):
            state.pair(old_key, new_key, "confirmed")
    _match_invisible(state)
    _match_by(state, lambda a: a.bpmn_id, "id")
    _match_by(state, lambda a: normalise(a.name) or None, "name")
    if scorer is None and embedder is not None:
        scorer = EmbeddingScorer(embedder)
    warnings = _match_semantically(state, scorer, settings)
    _match_invisible_by_neighbours(state)
    _propose_same_place(state)
    return Matching(
        pairs=tuple(state.pairs),
        ambiguous=tuple(state.ambiguous),
        unmatched_old=tuple(a.key for a in state.open_old() if a.kind != "invisible"),
        unmatched_new=tuple(a.key for a in state.open_new() if a.kind != "invisible"),
        warnings=tuple(warnings),
    )


class _State:
    def __init__(
        self, old: ActivityGraph, new: ActivityGraph, rejected: set[tuple[str, str]]
    ) -> None:
        self.old, self.new, self.rejected = old, new, rejected
        self.pairs: list[MatchPair] = []
        self.ambiguous: list[AmbiguousPair] = []
        self._used_old: set[str] = set()
        self.used_new: set[str] = set()

    def open_old(self) -> list[Activity]:
        return [a for a in self.old.activities if a.key not in self._used_old]

    def open_new(self) -> list[Activity]:
        return [a for a in self.new.activities if a.key not in self.used_new]

    def allowed(self, old: Activity, new: Activity) -> bool:
        if (old.semantic_contract or new.semantic_contract) and old.bpmn_id != new.bpmn_id:
            return False
        return old.kind == new.kind and (old.key, new.key) not in self.rejected

    def pair(
        self, old_key: str, new_key: str, method: MatchMethod, score: float | None = None
    ) -> None:
        self.pairs.append(MatchPair(old_key, new_key, method, score))
        self._used_old.add(old_key)
        self.used_new.add(new_key)


def _match_invisible(state: _State) -> None:
    # Invisible task keys are derived from the gateways around them, so equal keys mean "same spot".
    new_keys = {a.key for a in state.open_new() if a.kind == "invisible"}
    for activity in state.open_old():
        if activity.kind == "invisible" and activity.key in new_keys:
            state.pair(activity.key, activity.key, "id")


def _propose_same_place(state: _State) -> None:
    """A task renamed and redrawn has a new id and a new name; nothing above can pair it. If an
    unpaired task sits in exactly the same place (same type and lane, same paired neighbours), it
    is offered to a person as an ambiguous pair rather than reported as removed and added."""
    new_by_old = {p.old_key: p.new_key for p in state.pairs}
    offered_old = {a.old_key for a in state.ambiguous}
    offered_new = {a.new_key for a in state.ambiguous}
    places: dict[tuple[object, ...], list[Activity]] = {}
    for activity in state.open_new():
        if activity.kind == "task" and activity.key not in offered_new:
            places.setdefault(_place(state.new, activity, None), []).append(activity)
    for activity in state.open_old():
        if activity.kind != "task" or activity.key in offered_old:
            continue
        candidates = places.get(_place(state.old, activity, new_by_old), [])
        if len(candidates) == 1 and state.allowed(activity, candidates[0]):
            other = candidates[0]
            state.ambiguous.append(
                AmbiguousPair(activity.key, other.key, activity.name, other.name, 0.0, "place")
            )


def _place(
    graph: ActivityGraph, activity: Activity, translate: Mapping[str, str] | None
) -> tuple[object, ...]:
    def keys(found: Iterable[str]) -> frozenset[str]:
        if translate is None:
            return frozenset(found)
        return frozenset(translate.get(k, f"?{k}") for k in found)

    return (
        activity.type,
        activity.lane,
        keys(_visible_neighbours(graph, activity.key, forward=False)),
        keys(_visible_neighbours(graph, activity.key, forward=True)),
    )


def _visible_neighbours(graph: ActivityGraph, key: str, *, forward: bool) -> set[str]:
    """The nearest non-invisible activities before or after, looking through invisible tasks
    (whose own pairing may depend on this task)."""
    found: set[str] = set()
    seen = {key}
    frontier = [key]
    while frontier:
        current = frontier.pop()
        for nxt in graph.successors(current) if forward else graph.predecessors(current):
            if nxt in seen:
                continue
            seen.add(nxt)
            if graph.activity(nxt).kind == "invisible":
                frontier.append(nxt)
            else:
                found.add(nxt)
    return found


def _match_invisible_by_neighbours(state: _State) -> None:
    """Invisible tasks whose gateway ids changed (a redrawn diagram): pair those of the same kind
    whose neighbours are already paired. Repeated, since one pair can settle the next in a chain."""
    while True:
        new_by_old = {p.old_key: p.new_key for p in state.pairs}
        signatures: dict[tuple[object, ...], list[str]] = {}
        for activity in state.open_new():
            if activity.kind == "invisible":
                signatures.setdefault(_signature(state.new, activity, None), []).append(
                    activity.key
                )
        progress = False
        for activity in state.open_old():
            if activity.kind != "invisible":
                continue
            found = signatures.get(_signature(state.old, activity, new_by_old), [])
            if len(found) == 1 and found[0] not in state.used_new:
                state.pair(activity.key, found[0], "structure")
                progress = True
        if not progress and not _match_invisible_by_overlap(state):
            return


def _match_invisible_by_overlap(state: _State) -> bool:
    """A branch added to or taken from a block changes the neighbours of its invisible tasks, so
    in a redrawn draft no exact signature fits. Pair an invisible task with the one of the same
    kind and stack side whose paired neighbours overlap on both sides, when each is the other's
    only best candidate (Jaccard over the neighbours). Returns whether anything was paired."""
    new_by_old = {p.old_key: p.new_key for p in state.pairs}
    olds = [a for a in state.open_old() if a.kind == "invisible"]
    news = [a for a in state.open_new() if a.kind == "invisible"]
    scores: dict[tuple[str, str], float] = {}
    for old in olds:
        before, after = _sides(state.old, old, new_by_old)
        for new in news:
            if _role(old) != _role(new):
                continue
            n_before, n_after = _sides(state.new, new, None)
            if before & n_before and after & n_after:
                union = (before | after) | (n_before | n_after)
                scores[(old.key, new.key)] = len((before | after) & (n_before | n_after)) / len(
                    union
                )
    paired = False
    for (old_key, new_key), score in scores.items():
        rivals_old = [v for (o, _), v in scores.items() if o == old_key]
        rivals_new = [v for (_, n), v in scores.items() if n == new_key]
        unique = rivals_old.count(score) == 1 and rivals_new.count(score) == 1
        if unique and score == max(rivals_old) == max(rivals_new):
            state.pair(old_key, new_key, "structure", round(score, 3))
            paired = True
    return paired


def _role(activity: Activity) -> tuple[object, ...]:
    stack = activity.stack
    return (activity.invisible_kind, stack.kind if stack else None, stack.side if stack else None)


def _sides(
    graph: ActivityGraph, activity: Activity, translate: Mapping[str, str] | None
) -> tuple[frozenset[str], frozenset[str]]:
    """Paired neighbours before and after, in the new version's keys; unpaired ones are left out."""

    def keys(found: Iterable[str]) -> frozenset[str]:
        if translate is None:
            return frozenset(found)
        return frozenset(translate[k] for k in found if k in translate)

    return keys(graph.predecessors(activity.key)), keys(graph.successors(activity.key))


def _signature(
    graph: ActivityGraph, activity: Activity, translate: Mapping[str, str] | None
) -> tuple[object, ...]:
    """Kind plus the neighbours of an invisible task, in the new version's keys. A neighbour that
    is not paired yet makes the signature unmatchable."""

    def keys(found: Iterable[str]) -> frozenset[str]:
        if translate is None:
            return frozenset(found)
        return frozenset(translate.get(k, f"?{k}") for k in found)

    return (
        activity.invisible_kind,
        keys(graph.predecessors(activity.key)),
        keys(graph.successors(activity.key)),
    )


def _match_by(state: _State, key_of: Callable[[Activity], str | None], method: MatchMethod) -> None:
    """Pairs activities whose key is unique on both sides; duplicates go on to the semantic tier."""
    old_by_key = _group(state.open_old(), key_of)
    new_by_key = _group(state.open_new(), key_of)
    for key, olds in old_by_key.items():
        news = new_by_key.get(key, [])
        if len(olds) == 1 and len(news) == 1 and state.allowed(olds[0], news[0]):
            state.pair(olds[0].key, news[0].key, method)


def _group(
    activities: list[Activity], key_of: Callable[[Activity], str | None]
) -> dict[str, list[Activity]]:
    grouped: dict[str, list[Activity]] = {}
    for activity in activities:
        key = key_of(activity)
        if key:
            grouped.setdefault(key, []).append(activity)
    return grouped


def _match_semantically(
    state: _State, scorer: NameScorer | None, settings: MatchSettings
) -> list[str]:
    olds = [a for a in state.open_old() if a.kind != "invisible" and a.name]
    news = [a for a in state.open_new() if a.kind != "invisible" and a.name]
    if not olds or not news:
        return []
    if scorer is None:
        return ["Semantic matching is off; only ids and identical names were compared."]
    try:
        scores = scorer.scores([a.name for a in olds], [a.name for a in news])
    except EmbedderUnavailable as exc:
        return [f"Semantic matching was skipped: {exc}"]

    allowed = np.array([[state.allowed(o, n) for n in news] for o in olds])
    # Disallowed pairs get a score no assignment would want.
    rows, cols = linear_sum_assignment(np.where(allowed, scores, -1.0), maximize=True)
    for row, col in zip(rows, cols, strict=True):
        score = float(scores[row, col])
        if not allowed[row, col]:
            continue
        if score >= settings.threshold:
            state.pair(olds[row].key, news[col].key, "semantic", round(score, 4))
        elif score >= settings.ambiguous_from:
            state.ambiguous.append(
                AmbiguousPair(
                    olds[row].key, news[col].key, olds[row].name, news[col].name, round(score, 4)
                )
            )
    return []
