"""What the Agent Mapper looks at: one BPMN task in its context, and the code that might implement
it. Retrieval proposes, ranking keeps the list short; nothing here calls a model."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from app.bpmn.activity_graph import ActivityGraph
from app.bpmn.contracts import ActionContract
from app.core.layers import Layer
from app.mapping.models import MAPPED_LAYERS, Location, Target

PER_LAYER = 6
EXCERPT_LINES = 24
EXCERPT_CHARS = 1400


@dataclass(frozen=True)
class TaskContext:
    id: str
    name: str
    type: str
    lane: str | None
    process: str
    before: tuple[str, ...] = ()
    after: tuple[str, ...] = ()
    data_inputs: tuple[str, ...] = ()
    data_outputs: tuple[str, ...] = ()
    semantic_contract: ActionContract | None = None

    @property
    def search_text(self) -> str:
        return " ".join(
            [
                self.name,
                *self.data_inputs,
                *self.data_outputs,
                self.semantic_contract.model_dump_json() if self.semantic_contract else "",
            ]
        )


@dataclass(frozen=True)
class Candidate:
    layer: Layer
    target: Target
    location: Location
    excerpt: str
    signals: tuple[str, ...]
    score: float
    cites_task: bool = False
    # Reached in the code graph from code that cites the task: ranked before mere search hits.
    anchored: bool = False
    key: str = ""  # c1, c2, ... assigned once the list is final


def task_context(graph: ActivityGraph, task_id: str, process_name: str) -> TaskContext:
    activity = graph.activity(task_id)
    return TaskContext(
        id=task_id,
        name=activity.name or task_id,
        type=activity.type,
        lane=activity.lane,
        process=process_name,
        before=_named_neighbours(graph, task_id, forward=False),
        after=_named_neighbours(graph, task_id, forward=True),
        data_inputs=activity.data_inputs,
        data_outputs=activity.data_outputs,
        semantic_contract=activity.semantic_contract,
    )


def _named_neighbours(graph: ActivityGraph, key: str, *, forward: bool) -> tuple[str, ...]:
    """Names of the nearest named activities, looking through invisible tasks."""
    names: list[str] = []
    seen = {key}
    frontier = [key]
    while frontier:
        current = frontier.pop()
        for nxt in graph.successors(current) if forward else graph.predecessors(current):
            if nxt in seen:
                continue
            seen.add(nxt)
            activity = graph.activity(nxt)
            if activity.kind == "invisible" or not activity.name:
                frontier.append(nxt)
            else:
                names.append(activity.name)
    return tuple(dict.fromkeys(names))


def merge_candidates(found: Iterable[Candidate]) -> list[Candidate]:
    """One entry per target: the best score, a small bonus for each extra independent signal,
    then the strongest few per layer (code tied to the task's id first), numbered c1, c2, ..."""
    by_target: dict[str, Candidate] = {}
    for candidate in found:
        if candidate.layer not in MAPPED_LAYERS:
            continue
        current = by_target.get(candidate.target.key)
        if current is None:
            by_target[candidate.target.key] = candidate
            continue
        signals = tuple(dict.fromkeys(current.signals + candidate.signals))
        best = current if current.score >= candidate.score else candidate
        by_target[candidate.target.key] = replace(
            best,
            signals=signals,
            score=min(1.0, max(current.score, candidate.score) + 0.05),
            cites_task=current.cites_task or candidate.cites_task,
            anchored=current.anchored or candidate.anchored,
            excerpt=best.excerpt or current.excerpt or candidate.excerpt,
        )
    kept: list[Candidate] = []
    for layer in MAPPED_LAYERS:
        in_layer = [c for c in by_target.values() if c.layer == layer]
        in_layer.sort(key=lambda c: (not (c.anchored or c.cites_task), -c.score, c.target.key))
        kept.extend(in_layer[:PER_LAYER])
    return [replace(c, key=f"c{index}") for index, c in enumerate(kept, start=1)]


def excerpt(text: str) -> str:
    lines = text.splitlines()[:EXCERPT_LINES]
    clipped = "\n".join(lines)
    if len(clipped) > EXCERPT_CHARS:
        clipped = clipped[:EXCERPT_CHARS].rsplit("\n", 1)[0]
    return clipped


def by_layer(candidates: Sequence[Candidate]) -> dict[Layer, list[Candidate]]:
    grouped: dict[Layer, list[Candidate]] = {}
    for candidate in candidates:
        grouped.setdefault(candidate.layer, []).append(candidate)
    return grouped
