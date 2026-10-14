"""The Agent Mapper for one task, as a LangGraph graph:

    gather ──> verify (a model checks the candidates) ──> END
          └──> fallback (no model: only code that cites the task's id) ──> END

The graph returns suggestions; the caller stores them, so a run can also be replayed or evaluated
without touching the database.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.mapper.candidates import Candidate, TaskContext
from app.agents.mapper.prompts import MapperAnswer, NotApplicable, messages
from app.agents.mapper.retrieval import CandidateSource
from app.core.layers import Layer
from app.llm.base import LLM, Usage
from app.mapping.models import MAPPED_LAYERS, Exemption, TraceLink

MIN_CONFIDENCE = 0.5
FALLBACK_CONFIDENCE = 0.5
REASON_CHARS = 400


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    candidates: tuple[Candidate, ...]
    links: tuple[TraceLink, ...]
    exemptions: tuple[Exemption, ...]
    invalid_picks: int
    usage: Usage
    checked_by_model: bool


class _State(TypedDict, total=False):
    task: TaskContext
    candidates: list[Candidate]
    links: list[TraceLink]
    exemptions: list[Exemption]
    invalid_picks: int
    usage: Usage
    checked_by_model: bool


class MapperAgent:
    def __init__(
        self,
        source: CandidateSource,
        llm: LLM | None,
        *,
        process_id: str,
        snapshot_id: str,
        clock: Callable[[], datetime],
        new_id: Callable[[], str],
    ) -> None:
        self._source = source
        self._llm = llm
        self._process_id = process_id
        self._snapshot_id = snapshot_id
        self._clock = clock
        self._new_id = new_id
        graph = StateGraph(_State)
        graph.add_node("gather", self._gather)
        graph.add_node("verify", self._verify)
        graph.add_node("fallback", self._fallback)
        graph.add_edge(START, "gather")
        graph.add_conditional_edges("gather", self._route, ["verify", "fallback", END])
        graph.add_edge("verify", END)
        graph.add_edge("fallback", END)
        self._graph = graph.compile()

    async def run(self, task: TaskContext) -> TaskResult:
        state: _State = await self._graph.ainvoke({"task": task})  # type: ignore[assignment]
        return TaskResult(
            task_id=task.id,
            candidates=tuple(state.get("candidates", [])),
            links=tuple(state.get("links", [])),
            exemptions=tuple(state.get("exemptions", [])),
            invalid_picks=state.get("invalid_picks", 0),
            usage=state.get("usage", Usage()),
            checked_by_model=state.get("checked_by_model", False),
        )

    # --- nodes --------------------------------------------------------------------------------

    async def _gather(self, state: _State) -> _State:
        return {"candidates": await self._source.gather(self._snapshot_id, state["task"])}

    def _route(self, state: _State) -> Literal["verify", "fallback", "__end__"]:
        if not state["candidates"]:
            return "__end__"
        return "verify" if self._llm is not None else "fallback"

    async def _verify(self, state: _State) -> _State:
        assert self._llm is not None
        task, candidates = state["task"], state["candidates"]
        reply = await self._llm.structured(MapperAnswer, messages(task, candidates))
        links, invalid = self._links_from(task, candidates, reply.value)
        linked_layers = {link.layer for link in links}
        exemptions = [
            self._exemption(task, item.layer, item.reason)
            for item in _first_per_layer(reply.value)
            if item.layer in MAPPED_LAYERS and item.layer not in linked_layers
        ]
        return {
            "links": links,
            "exemptions": exemptions,
            "invalid_picks": invalid,
            "usage": reply.usage,
            "checked_by_model": True,
        }

    async def _fallback(self, state: _State) -> _State:
        task = state["task"]
        links = [
            self._link(
                task,
                candidate,
                FALLBACK_CONFIDENCE,
                f"Cites {task.id}. Not checked by a model: no language model is configured.",
                source="trace",
            )
            for candidate in state["candidates"]
            if candidate.cites_task
        ]
        return {"links": links, "checked_by_model": False}

    # --- helpers ------------------------------------------------------------------------------

    def _links_from(
        self, task: TaskContext, candidates: list[Candidate], answer: MapperAnswer
    ) -> tuple[list[TraceLink], int]:
        by_key = {c.key: c for c in candidates}
        links: dict[str, TraceLink] = {}
        invalid = 0
        for pick in answer.picks:
            candidate = by_key.get(pick.candidate.strip().lower())
            if candidate is None:
                invalid += 1  # an id the model made up: counted, never stored
                continue
            confidence = min(max(pick.confidence, 0.0), 1.0)
            if confidence < MIN_CONFIDENCE or candidate.target.key in links:
                continue
            links[candidate.target.key] = self._link(
                task, candidate, round(confidence, 2), pick.reason, source="agent"
            )
        return list(links.values()), invalid

    def _link(
        self,
        task: TaskContext,
        candidate: Candidate,
        confidence: float,
        reason: str,
        *,
        source: Literal["agent", "trace"],
    ) -> TraceLink:
        now = self._clock()
        return TraceLink(
            id=self._new_id(),
            process_id=self._process_id,
            activity_id=task.id,
            layer=candidate.layer,
            target=candidate.target,
            status="suggested",
            source=source,
            confidence=confidence,
            reason=_clip(reason),
            created_at=now,
            updated_at=now,
        )

    def _exemption(self, task: TaskContext, layer: Layer, reason: str) -> Exemption:
        now = self._clock()
        return Exemption(
            process_id=self._process_id,
            activity_id=task.id,
            layer=layer,
            status="suggested",
            source="agent",
            reason=_clip(reason),
            created_at=now,
            updated_at=now,
        )


def _first_per_layer(answer: MapperAnswer) -> list[NotApplicable]:
    seen: dict[Layer, NotApplicable] = {}
    for item in answer.not_applicable:
        seen.setdefault(item.layer, item)
    return list(seen.values())


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= REASON_CHARS else text[: REASON_CHARS - 1] + "…"
