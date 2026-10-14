"""One turn of the revision thread as a LangGraph graph:

    classify -> question -> answer -> END
             -> revise   -> (the planner, through `revise`) -> END

The classifier only sorts the message and, for a change, states it as a constraint. Making the new
version is the planning service's work, handed in as `revise`, so a revision is checked exactly
like a first plan.
"""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.reviser.answers import Classification, PlanAnswer
from app.agents.reviser.prompts import answer_messages, classify_messages
from app.llm.base import LLM, Message, Usage
from app.plans.models import Intent, Plan, PlanLayer, PlanMessage, TraceEntry

Progress = Callable[[str, float, str], None]


class Revise(Protocol):
    def __call__(self, classification: Classification) -> Awaitable[Plan]: ...


@dataclass(frozen=True)
class Turn:
    process: str
    plan: Plan
    message: str
    history: tuple[PlanMessage, ...] = ()


@dataclass(frozen=True)
class ReviserModels:
    classifier: LLM
    answerer: LLM


@dataclass
class TurnOutcome:
    intent: Intent
    answer: str = ""
    step_ids: tuple[str, ...] = ()
    constraint: str = ""
    layers: tuple[PlanLayer, ...] = ()
    plan: Plan | None = None
    usage: Usage = field(default_factory=Usage)
    trace: list[TraceEntry] = field(default_factory=list)


class _State(TypedDict, total=False):
    classification: Classification
    answer: PlanAnswer
    plan: Plan


class ReviserAgent:
    def __init__(
        self,
        turn: Turn,
        models: ReviserModels,
        revise: Revise,
        progress: Progress,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> None:
        self._turn = turn
        self._models = models
        self._revise = revise
        self._progress = progress
        self._check_cancelled = check_cancelled
        self._usage = Usage()
        self._trace: list[TraceEntry] = []

        graph = StateGraph(_State)
        graph.add_node("classify", self._classify)
        graph.add_node("answer", self._answer)
        graph.add_node("revise", self._revision)
        graph.add_edge(START, "classify")
        graph.add_conditional_edges("classify", self._route, ["answer", "revise"])
        graph.add_edge("answer", END)
        graph.add_edge("revise", END)
        self._graph = graph.compile()

    async def run(self) -> TurnOutcome:
        state: _State = await self._graph.ainvoke({})  # type: ignore[assignment]
        classification = state["classification"]
        if classification.intent == "question":
            answer = state["answer"]
            known = {s.id for s in self._turn.plan.steps}
            cited = dict.fromkeys(i.strip().upper() for i in answer.step_ids)
            return TurnOutcome(
                intent="question",
                answer=answer.answer.strip(),
                step_ids=tuple(i for i in cited if i in known),
                usage=self._usage,
                trace=self._trace,
            )
        return TurnOutcome(
            intent="revise",
            constraint=classification.constraint,
            layers=tuple(dict.fromkeys(classification.layers)),
            plan=state["plan"],
            usage=self._usage,
            trace=self._trace,
        )

    async def _classify(self, state: _State) -> _State:
        self._progress("classifying", 0.05, "Reading the message")
        turn = self._turn
        messages = classify_messages(
            language=turn.plan.language,
            process=turn.process,
            plan=turn.plan,
            message=turn.message,
            history=turn.history,
        )
        found = await self._call("classify", self._models.classifier, Classification, messages)
        if found.intent == "revise" and not found.constraint.strip():
            found = found.model_copy(update={"constraint": turn.message.strip()})
        else:
            found = found.model_copy(update={"constraint": found.constraint.strip()})
        return {"classification": found}

    def _route(self, state: _State) -> Literal["answer", "revise"]:
        return "answer" if state["classification"].intent == "question" else "revise"

    async def _answer(self, state: _State) -> _State:
        self._progress("answering", 0.3, "Answering from the plan")
        turn = self._turn
        messages = answer_messages(
            language=turn.plan.language,
            process=turn.process,
            plan=turn.plan,
            message=turn.message,
            history=turn.history,
        )
        return {"answer": await self._call("answer", self._models.answerer, PlanAnswer, messages)}

    async def _revision(self, state: _State) -> _State:
        self._check_cancelled()
        return {"plan": await self._revise(state["classification"])}

    async def _call[T: PlanAnswer | Classification](
        self, node: str, llm: LLM, schema: type[T], messages: list[Message]
    ) -> T:
        self._check_cancelled()
        started = time.monotonic()
        reply = await llm.structured(schema, messages)  # a failure is the caller's to report
        self._usage = self._usage + reply.usage
        self._trace.append(
            TraceEntry(
                node=node,
                summary=_summary(reply.value),
                duration_ms=int((time.monotonic() - started) * 1000),
                input_tokens=reply.usage.input_tokens,
                output_tokens=reply.usage.output_tokens,
                calls=reply.usage.calls,
            )
        )
        return reply.value


def _summary(value: PlanAnswer | Classification) -> str:
    if isinstance(value, Classification):
        layers = f" ({', '.join(value.layers)})" if value.layers else ""
        return f"{value.intent}{layers}"
    return f"answered, citing {len(value.step_ids)} steps"
