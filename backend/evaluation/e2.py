"""E2: how accurately does the Agent Mapper link BPMN tasks to the code that implements them?

Compared on the same ground truth (eval/ground_truth), as an ablation:
- search: hybrid search for the task's name, the top hit per layer;
- trace ids: only code that cites the task's BPMN id (what the mapper does without a model);
- retrieval: the mapper's candidates (ids, search and the code graph), the top one per layer;
- agent: the full mapper, where a model picks among the candidates (needs a configured model).

Recall is counted per (task, layer) slot: found if any prediction is one of the right answers.
Precision is counted per prediction: right if it is one of the right answers for its slot.
"""

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents.mapper.candidates import Candidate, task_context
from app.agents.mapper.graph import MapperAgent
from app.agents.mapper.retrieval import Neo4jCandidateSource, candidate_from_hit
from app.bpmn.activity_graph import build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.embedding.base import Embedder
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.graphstore.processes import Neo4jProcessRepository
from app.llm.base import LLM, Usage
from app.mapping.view import mappable_activities
from app.search.hybrid import hybrid_search
from evaluation.metrics import Score

Slot = tuple[str, str]  # (task, layer)


@dataclass(frozen=True)
class Truth:
    answers: dict[Slot, frozenset[str]]  # target keys that count as right

    @classmethod
    def load(cls, path: Path) -> "Truth":
        data = json.loads(path.read_text())
        answers: dict[Slot, set[str]] = defaultdict(set)
        for link in data["links"]:
            target = link["target"]
            answers[(link["activity_id"], link["layer"])].add(f"{target['kind']}:{target['ref']}")
        return cls({slot: frozenset(keys) for slot, keys in answers.items()})

    @property
    def layers(self) -> list[str]:
        return sorted({layer for _, layer in self.answers})

    @property
    def tasks(self) -> list[str]:
        return sorted({task for task, _ in self.answers})


def wrong_picks(truth: Truth, predictions: Mapping[Slot, Iterable[str]]) -> dict[str, int]:
    """Predictions outside the ground truth, by a fixed rule, so precision can be read fairly:
    an OpenAPI operation documents an endpoint, a table is data the task writes, and neither is
    in the (deliberately narrow) ground truth."""
    counts: dict[str, int] = defaultdict(int)
    for slot, keys in predictions.items():
        right = truth.answers.get(slot)
        if right is None:
            continue
        for key in set(keys) - right:
            if key.startswith("symbol:") and "openapi" in key.split("::")[0]:
                counts["OpenAPI operation"] += 1
            elif key.startswith("table:"):
                counts["database table"] += 1
            elif "/domain/" in key:
                counts["domain logic"] += 1
            else:
                counts["other"] += 1
    return dict(counts)


def score(truth: Truth, predictions: Mapping[Slot, Iterable[str]]) -> dict[str, Any]:
    by_layer: dict[str, Score] = defaultdict(Score)
    slots: dict[str, Score] = defaultdict(Score)
    for (task, layer), right in truth.answers.items():
        predicted = set(predictions.get((task, layer), ()))
        hits = predicted & right
        by_layer[layer] = by_layer[layer] + Score(tp=len(hits), fp=len(predicted - right))
        slots[layer] = slots[layer] + (Score(tp=1) if hits else Score(fn=1))
    rows = {}
    for layer in truth.layers:
        rows[layer] = {
            "precision": by_layer[layer].precision,
            "recall": slots[layer].recall,
            "f1": _f1(by_layer[layer].precision, slots[layer].recall),
        }
    precision = sum((by_layer[x] for x in truth.layers), Score()).precision
    recall = sum((slots[x] for x in truth.layers), Score()).recall
    rows["all"] = {"precision": precision, "recall": recall, "f1": _f1(precision, recall)}
    return rows


async def run(
    graph: GraphStore,
    embedder: Embedder | None,
    llm: LLM | None,
    project_id: str,
    process_id: str,
    truth: Truth,
) -> dict[str, Any]:
    code = Neo4jCodeRepository(graph)
    snapshot = await code.current(project_id)
    if snapshot is None:
        raise SystemExit("The project has no code index. Index it in the app first.")
    process = await Neo4jProcessRepository(graph).get(process_id)
    xml = await Neo4jProcessRepository(graph).xml(process_id, "baseline")
    if process is None or xml is None:
        raise SystemExit(f"No process {process_id}.")
    bpmn = parse_bpmn(xml.encode()).process(process.bpmn_process_id)
    assert bpmn is not None
    activity_graph = build_activity_graph(bpmn)
    tasks = [a for a in mappable_activities(activity_graph) if a.id in truth.tasks]
    source = Neo4jCandidateSource(graph, embedder)

    search: dict[Slot, list[str]] = {}
    trace: dict[Slot, list[str]] = defaultdict(list)
    retrieval: dict[Slot, list[str]] = {}
    agent: dict[Slot, list[str]] = defaultdict(list)
    usage = Usage()
    for activity in tasks:
        context = task_context(activity_graph, activity.id, process.name)
        for layer in truth.layers:
            hits = await hybrid_search(
                code, embedder, snapshot.id, context.search_text, layer=layer, limit=1
            )
            search[(activity.id, layer)] = [
                candidate_from_hit(h.chunk, 0, "").target.key for h in hits.hits
            ]
        candidates = await source.gather(snapshot.id, context)
        for candidate in candidates:
            if candidate.cites_task:
                trace[(activity.id, str(candidate.layer))].append(candidate.target.key)
        for layer in truth.layers:
            first = _first(candidates, layer)
            retrieval[(activity.id, layer)] = [first.target.key] if first else []
        if llm is not None:
            mapper = MapperAgent(
                _Fixed(candidates),
                llm,
                process_id=process_id,
                snapshot_id=snapshot.id,
                clock=lambda: datetime.now(UTC),
                new_id=lambda: "eval",
            )
            result = await mapper.run(context)
            usage = usage + result.usage
            for link in result.links:
                agent[(activity.id, str(link.layer))].append(link.target.key)

    conditions = {"search": search, "trace ids": trace, "retrieval": retrieval}
    if llm is not None:
        conditions["agent"] = agent
    return {
        "snapshot_id": snapshot.id,
        "tasks": [a.id for a in tasks],
        "model": llm.model_id if llm else None,
        "usage": {"calls": usage.calls, "tokens": usage.input_tokens + usage.output_tokens},
        "scores": {name: score(truth, predictions) for name, predictions in conditions.items()},
        "wrong_picks": {name: wrong_picks(truth, p) for name, p in conditions.items()},
        "missed": {
            name: sorted(
                f"{task}|{layer}"
                for (task, layer), right in truth.answers.items()
                if not set(p.get((task, layer), ())) & right
            )
            for name, p in conditions.items()
        },
        "predictions": {
            name: {f"{task}|{layer}": keys for (task, layer), keys in sorted(predictions.items())}
            for name, predictions in conditions.items()
        },
    }


class _Fixed:
    """Hands the mapper the candidates already gathered, so every condition sees the same."""

    def __init__(self, candidates: list[Candidate]) -> None:
        self._candidates = candidates

    async def gather(self, snapshot_id: str, task: Any) -> list[Candidate]:
        return self._candidates


def _first(candidates: list[Candidate], layer: str) -> Candidate | None:
    return next((c for c in candidates if str(c.layer) == layer), None)


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    return (
        0.0 if precision + recall == 0 else round(2 * precision * recall / (precision + recall), 4)
    )
