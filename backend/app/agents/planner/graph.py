"""The planning run as a LangGraph graph:

    analyse (one call per change) -> plan (one call per layer group) -> assemble -> review
        review with high findings -> plan again for those groups (once) -> assemble -> review
        otherwise -> END

A revision skips the analyst, whose decisions are already in the plan, and plans again only the
groups that hold the layers the user's request touches; the other groups' steps go into the
assembly as they were, and are checked again like new ones.

Models only propose; `assemble` checks everything against the index. Calls run concurrently but
never more than a few at a time, and a run stops calling models once its token budget is spent,
leaving a plan marked partial rather than failing. The layer groups are planned one after the
other, so that each uses the names of the steps written before it.
"""

import asyncio
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from app.agents.planner.answers import (
    AnalystAnswer,
    DraftStep,
    NotNeeded,
    PlannerAnswer,
    ReviewAnswer,
    ReviewFinding,
)
from app.agents.planner.prompts import analyst_messages, planner_messages, reviewer_messages
from app.diff.changes import Change
from app.llm.base import LLM, LLMFailed, Message, Usage
from app.plans.assemble import Assembly, assemble
from app.plans.contracts import allowed_values, unknown_values
from app.plans.evidence import ChangeContext, EvidenceBook, Inventory
from app.plans.models import (
    LAYER_ORDER,
    ChecklistCoverage,
    Evidence,
    Finding,
    PlanLayer,
    Step,
    TraceEntry,
)

GROUPS: tuple[tuple[PlanLayer, ...], ...] = (
    ("db", "state"),
    ("api", "usecase"),
    ("ui", "style"),
    ("test",),
)
MAX_CONCURRENT_CALLS = 3
MAX_EVIDENCE_PER_GROUP = 40

# Where each node sits on the job's 0..1 progress. A planner call can take a minute or more, so the
# bar also moves inside "analyse" and "plan" each time one call comes back.
ANALYSE_BAND = (0.05, 0.15)
PLAN_BAND = (0.15, 0.55)
FIX_BAND = (0.70, 0.85)

Progress = Callable[[str, float, str], None]

# Changes about an event (start, end, intermediate) that the analyst would only mark not applicable.
_MARKER_TYPES = frozenset(
    {
        "ACTIVITY_ADDED",
        "ACTIVITY_REMOVED",
        "INSERT_TASK",
        "REMOVE_TASK_WITH_REWIRE",
        "ACTOR_CHANGED",
    }
)
MARKER_REASON = {
    "id": (
        "Event ini hanya penanda di diagram dan tidak punya catatan; "
        "tidak ada kode yang perlu diubah."
    ),
    "en": "This event only marks a point in the diagram and has no note; no code has to change.",
}
# For experiment E3: "no-review" leaves out the model's review (the deterministic checks stay);
# "single-shot" is retrieval plus one call for every layer, the plain RAG baseline.
Variant = Literal["full", "no-review", "single-shot"]


@dataclass(frozen=True)
class PlannerRevision:
    previous: tuple[Step, ...]  # the steps of the version being revised
    coverage: tuple[ChecklistCoverage, ...]  # its checklist coverage, with the reasons given
    constraints: tuple[str, ...]  # every constraint so far, the newest last
    layers: tuple[PlanLayer, ...]  # the layers the request touches; none means all
    message: str = ""  # the newest request in the user's own words


@dataclass(frozen=True)
class PlanningInputs:
    process: str
    language: str
    changes: tuple[Change, ...]  # top-level, in plan order
    contexts: Mapping[str, ChangeContext]  # by change id
    gateway_notes: Mapping[str, str]
    inventory: Inventory
    book: EvidenceBook
    token_budget: int
    variant: Variant = "full"
    revision: PlannerRevision | None = None
    process_notes: tuple[str, ...] = ()  # the new version's notes on the process itself
    # What other processes planned earlier in the same project run (app.plans.project).
    elsewhere: tuple[str, ...] = ()
    flow: tuple[str, ...] = ()  # the new version in flow order (app.plans.flow)


@dataclass(frozen=True)
class Models:
    analyst: LLM
    planner: LLM
    reviewer: LLM


@dataclass
class PlanningResult:
    assembly: Assembly
    review: ReviewAnswer | None
    analyses: dict[str, AnalystAnswer]
    risks: list[str]
    trace: list[TraceEntry]
    usage: Usage
    partial_reasons: list[str] = field(default_factory=list)
    contract_findings: list[Finding] = field(default_factory=list)


class _State(TypedDict, total=False):
    analyses: dict[str, AnalystAnswer]
    drafts: dict[tuple[PlanLayer, ...], list[DraftStep]]
    risks: list[str]
    assembly: Assembly
    review: ReviewAnswer | None
    rounds: int
    feedback: dict[tuple[PlanLayer, ...], list[Finding]]
    contract: list[Finding]


class PlannerAgent:
    def __init__(
        self,
        inputs: PlanningInputs,
        models: Models,
        progress: Progress,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> None:
        self._in = inputs
        self._models = models
        self._progress = progress
        self._check_cancelled = check_cancelled
        self._aliases = {f"C{i}": c.id for i, c in enumerate(inputs.changes, start=1)}
        self._by_alias = {a: c for a, c in zip(self._aliases, inputs.changes, strict=True)}
        self._alias_of = {change_id: alias for alias, change_id in self._aliases.items()}
        self._folders: dict[str, list[str]] = {
            layer: [_with_latest(f, inputs.inventory) for f in inputs.inventory.folders(layer)]
            for g in GROUPS
            for layer in g
        }
        self._limit = asyncio.Semaphore(MAX_CONCURRENT_CALLS)
        self.trace: list[TraceEntry] = []
        self.usage = Usage()
        self.partial: list[str] = []

        graph = StateGraph(_State)
        graph.add_node("plan", self._plan)
        graph.add_node("assemble", self._assemble)
        if inputs.variant == "single-shot":
            self._groups: tuple[tuple[PlanLayer, ...], ...] = (LAYER_ORDER,)
            graph.add_edge(START, "plan")
            graph.add_edge("plan", "assemble")
            graph.add_edge("assemble", END)
        else:
            self._groups = GROUPS
            graph.add_node("review", self._review)
            if inputs.revision is None:
                graph.add_node("analyse", self._analyse)
                graph.add_edge(START, "analyse")
                graph.add_edge("analyse", "plan")
            else:
                graph.add_node("keep", self._keep)
                graph.add_edge(START, "keep")
                graph.add_edge("keep", "plan")
            graph.add_edge("plan", "assemble")
            graph.add_edge("assemble", "review")
            graph.add_conditional_edges("review", self._after_review, ["plan", END])
        self._graph = graph.compile()

    async def run(self) -> PlanningResult:
        state: _State = await self._graph.ainvoke({"rounds": 0})  # type: ignore[assignment]
        return PlanningResult(
            assembly=state["assembly"],
            review=state.get("review"),
            analyses=state.get("analyses", {}),
            risks=state.get("risks", []),
            trace=self.trace,
            usage=self.usage,
            partial_reasons=self.partial,
            contract_findings=state.get("contract", []),
        )

    # --- nodes --------------------------------------------------------------------------------

    async def _analyse(self, state: _State) -> _State:
        total = len(self._in.changes)
        start, end = ANALYSE_BAND
        self._progress("analysing", start, f"Analysing {total} changes")
        done = 0

        async def one(alias: str, change: Change) -> tuple[str, AnalystAnswer | None]:
            nonlocal done
            if not change.checklist:
                done += 1
                return change.id, self._nothing_to_check(alias)
            if _bare_marker(change):
                done += 1
                return change.id, self._marker_answer(alias, change)
            context = self._in.contexts[change.id]
            messages = analyst_messages(
                language=self._in.language,
                process=self._in.process,
                alias=alias,
                change=change,
                tasks=context.tasks,
                gateway_notes=self._in.gateway_notes,
                folders=self._folders,
                evidence=context.evidence,
                related=[(a, c) for a, c in self._by_alias.items() if a != alias],
                process_notes=self._in.process_notes,
                elsewhere=self._in.elsewhere,
                flow=self._in.flow,
            )
            answer = await self._call(
                f"analyse {alias}", self._models.analyst, AnalystAnswer, messages
            )
            done += 1
            self._progress(
                "analysing",
                start + (end - start) * done / total,
                f"{done} of {total} changes analysed",
            )
            return change.id, answer

        results = await asyncio.gather(*(one(a, c) for a, c in self._by_alias.items()))
        return {"analyses": {cid: a for cid, a in results if a is not None}}

    def _nothing_to_check(self, alias: str) -> AnalystAnswer:
        """A change with an empty checklist, such as a call activity whose code belongs to the
        process it calls: there is nothing for the analyst to answer."""
        self.trace.append(
            TraceEntry(
                node=f"analyse {alias}",
                summary="nothing on the checklist: no model call",
                duration_ms=0,
            )
        )
        return AnalystAnswer()

    def _open_layers(self, analyses: Mapping[str, AnalystAnswer]) -> set[str]:
        """Layers that still have something to plan: a checklist item not ruled out, or an
        impact the analyst found."""
        ruled_out = {
            (change_id, n.checklist_item)
            for change_id, answer in analyses.items()
            for n in answer.not_applicable
        }
        layers = {
            item.layer
            for change in self._in.changes
            for item in change.checklist
            if (change.id, item.id) not in ruled_out
        }
        return layers | {i.layer for a in analyses.values() for i in a.items}

    def _marker_answer(self, alias: str, change: Change) -> AnalystAnswer:
        """An event that only marks a point and carries no note has no code of its own; asking a
        model to say so costs a call and returns the same answer every time."""
        reason = MARKER_REASON.get(self._in.language, MARKER_REASON["en"])
        self.trace.append(
            TraceEntry(
                node=f"analyse {alias}",
                summary="event without a note: no model call",
                duration_ms=0,
            )
        )
        return AnalystAnswer(
            not_applicable=[
                NotNeeded(checklist_item=item.id, reason=reason) for item in change.checklist
            ]
        )

    async def _keep(self, state: _State) -> _State:
        """For a revision: the earlier steps of the groups the request does not touch, as drafts,
        and the earlier reasons for items that do not apply, as the analysis."""
        revision = self._in.revision
        assert revision is not None
        started = time.monotonic()
        touched = self._touched(revision)
        drafts = {
            group: [
                _as_draft(s, self._alias_of, self._in.book)
                for s in revision.previous
                if s.layer in group
            ]
            for group in self._groups
            if group not in touched
        }
        analyses = {
            change.id: AnalystAnswer(
                not_applicable=[
                    NotNeeded(checklist_item=c.item_id, reason=c.reason or "")
                    for c in revision.coverage
                    if c.change_id == change.id and c.status == "not_applicable"
                ]
            )
            for change in self._in.changes
        }
        kept = sum(len(d) for d in drafts.values())
        self.trace.append(
            TraceEntry(
                node="keep",
                summary=f"{kept} steps kept; planning again: "
                + ", ".join("+".join(g) for g in touched),
                duration_ms=_ms(started),
            )
        )
        return {"drafts": drafts, "analyses": analyses}

    def _touched(self, revision: PlannerRevision) -> list[tuple[PlanLayer, ...]]:
        if not revision.layers:
            return list(self._groups)
        return [g for g in self._groups if set(g) & set(revision.layers)]

    def _may_fill(self, group: tuple[PlanLayer, ...]) -> bool:
        """A revision leaves the layers the user did not ask about as they were, gaps included."""
        revision = self._in.revision
        return revision is None or group in self._touched(revision)

    async def _plan(self, state: _State) -> _State:
        feedback = state.get("feedback", {})
        revision = self._in.revision
        if feedback:
            groups = [g for g in self._groups if g in feedback]
        elif revision is not None:
            groups = self._touched(revision)
        else:
            groups = list(self._groups)
        analyses = state.get("analyses", {})
        if not feedback and revision is None:
            open_layers = self._open_layers(analyses)
            idle = [g for g in groups if not set(g) & open_layers]
            groups = [g for g in groups if set(g) & open_layers]
            if idle:
                self.trace.append(
                    TraceEntry(
                        node="plan",
                        summary="nothing left to plan for "
                        + ", ".join(_group_name(g) for g in idle)
                        + ": no model call",
                        duration_ms=0,
                    )
                )
            if not groups:
                return {
                    "drafts": dict(state.get("drafts", {})),
                    "rounds": state.get("rounds", 0) + 1,
                }
        stage, (start, end) = ("fixing", FIX_BAND) if feedback else ("planning", PLAN_BAND)
        names = ", ".join(_group_name(g) for g in groups)
        if feedback:
            issues = sum(len(feedback[g]) for g in groups)
            opening = (
                f"Review found {issues} issue{'' if issues == 1 else 's'}; writing {names} again"
            )
        else:
            opening = f"Writing steps for {names}"
        self._progress(stage, start, opening)
        waiting = list(groups)

        def finished(group: tuple[PlanLayer, ...]) -> None:
            waiting.remove(group)
            done = len(groups) - len(waiting)
            rest = ", ".join(_group_name(g) for g in waiting)
            self._progress(
                stage,
                start + (end - start) * done / len(groups),
                f"{done} of {len(groups)} groups written · "
                + (f"waiting for {rest}" if waiting else "all groups done"),
            )

        drafts = dict(state.get("drafts", {}))
        risks = list(state.get("risks", []))

        async def one(group: tuple[PlanLayer, ...]) -> PlannerAnswer | None:
            if feedback and "assembly" in state:
                previous = [s for s in state["assembly"].steps if s.layer in group]
            elif revision is not None:
                previous = [s for s in revision.previous if s.layer in group]
            else:
                previous = []
            messages = planner_messages(
                language=self._in.language,
                process=self._in.process,
                layers=group,
                changes=self._by_alias,
                analyses=analyses,
                folders=self._folders,
                evidence=self._evidence_for(group, analyses, previous),
                feedback=feedback.get(group, []),
                previous=previous,
                constraints=self._constraints,
                request=self._request,
                process_notes=self._in.process_notes,
                elsewhere=self._in.elsewhere,
                flow=self._in.flow,
                written=[s for g in self._groups if g != group for s in drafts.get(g, [])],
            )
            answer = await self._call(
                f"plan {_group_name(group)}", self._models.planner, PlannerAnswer, messages
            )
            finished(group)
            return answer

        # One after the other, in layer order: each group uses the names the ones before it chose.
        for group in groups:
            answer = await one(group)
            if answer is not None:
                drafts[group] = [s for s in answer.steps if s.layer in group]
                risks += answer.risks
            elif revision is not None and group not in drafts:
                # A revision never loses steps to a failed call: the group stays as it was.
                drafts[group] = [
                    _as_draft(s, self._alias_of, self._in.book)
                    for s in revision.previous
                    if s.layer in group
                ]
                self.partial.append(f"plan {'+'.join(group)}: kept the earlier steps")
        return {"drafts": drafts, "risks": risks, "rounds": state.get("rounds", 0) + 1}

    async def _assemble(self, state: _State) -> _State:
        self._progress(
            "validating",
            0.6 if state.get("rounds", 1) == 1 else 0.85,
            "Checking steps against the index",
        )
        started = time.monotonic()
        drafts = [step for group in self._groups for step in state.get("drafts", {}).get(group, [])]
        result = assemble(
            self._in.changes,
            self._aliases,
            state.get("analyses", {}),
            drafts,
            self._in.inventory,
            self._in.book,
        )
        self.trace.append(
            TraceEntry(
                node="validate",
                summary=f"{len(result.steps)} steps kept, {len(result.dropped)} items dropped",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        )
        return {"assembly": result}

    async def _review(self, state: _State) -> _State:
        self._progress(
            "reviewing", 0.65 if state.get("rounds", 1) == 1 else 0.9, "Reviewing the plan"
        )
        assembly = state["assembly"]
        missing = [
            f"{c.change_id} {c.item_id}: {c.text}"
            for c in assembly.coverage
            if c.status == "missing"
        ]
        ruled_out = [
            f"{self._alias_of.get(c.change_id, c.change_id)} {c.item_id}: {c.reason or ''}"
            for c in assembly.coverage
            if c.status == "not_applicable"
        ]
        messages = reviewer_messages(
            language=self._in.language,
            process=self._in.process,
            changes=self._by_alias,
            gateway_notes=self._in.gateway_notes,
            steps=assembly.steps,
            missing=missing,
            constraints=self._constraints,
            request=self._request,
            ruled_out=ruled_out,
            flow=self._in.flow,
            process_notes=self._in.process_notes,
        )
        if not assembly.steps and not missing:
            self.trace.append(
                TraceEntry(
                    node="review", summary="no steps to review: no model call", duration_ms=0
                )
            )
        review = (
            None
            if self._in.variant == "no-review" or (not assembly.steps and not missing)
            else await self._call("review", self._models.reviewer, ReviewAnswer, messages)
        )
        # Checked without a model: values the code writes that the database would refuse.
        contract = unknown_values(assembly.steps, allowed_values(self._in.book.items.values()))
        gaps = _missing_items(assembly)
        contract += gaps
        feedback: dict[tuple[PlanLayer, ...], list[Finding]] = {}
        for finding in contract:
            layer = finding.layer or "db"
            group = next(g for g in GROUPS if layer in g)
            if finding in gaps and not self._may_fill(group):
                continue
            feedback.setdefault(group, []).append(finding)
        if review is not None:
            for reported in review.findings:
                if reported.severity != "high":
                    continue
                layers = _finding_layers(reported, assembly)
                for group in [g for g in GROUPS if set(g) & layers]:
                    feedback.setdefault(group, []).append(
                        Finding(
                            severity="high",
                            message=reported.message,
                            step_ids=tuple(reported.step_ids),
                            layer=next(layer for layer in group if layer in layers),
                        )
                    )
        prior = state.get("review")
        if review is None and prior is not None:
            # Keep the first review rather than none; the replanned steps went unreviewed.
            self.partial.append("review: the replanned steps were not reviewed again")
            review = prior
        return {"review": review, "feedback": feedback, "contract": contract}

    def _after_review(self, state: _State) -> Literal["plan", "__end__"]:
        if state.get("feedback") and state.get("rounds", 0) < 2 and not self._spent():
            return "plan"
        return "__end__"

    # --- helpers ------------------------------------------------------------------------------

    @property
    def _constraints(self) -> tuple[str, ...]:
        return self._in.revision.constraints if self._in.revision else ()

    @property
    def _request(self) -> str:
        return self._in.revision.message if self._in.revision else ""

    def _evidence_for(
        self,
        group: tuple[PlanLayer, ...],
        analyses: Mapping[str, AnalystAnswer],
        previous: Sequence[Step] = (),
    ) -> list[Evidence]:
        cited = {
            e.strip().upper()
            for a in analyses.values()
            for item in a.items
            if item.layer in group
            for e in item.evidence
        }
        for step in previous:
            for evidence in step.evidence:
                known = self._in.book.at(evidence.path, evidence.start_line)
                if known is not None:
                    cited.add(known.id)
        items = self._in.book.items.values()
        # What the analyst (or the earlier steps) cited comes first, so the cap never hides it.
        first = [e for e in items if e.id in cited]
        then = [e for e in items if e.id not in cited and e.layer in group]
        return [*first, *then][:MAX_EVIDENCE_PER_GROUP]

    def _spent(self) -> bool:
        return self.usage.input_tokens + self.usage.output_tokens >= self._in.token_budget

    async def _call[T: BaseModel](
        self, node: str, llm: LLM, schema: type[T], messages: Sequence[Message]
    ) -> T | None:
        async with self._limit:
            # Checked after waiting for a slot: calls queued behind others see what those spent.
            # The budget can still be passed by the calls already running (at most a few).
            self._check_cancelled()
            if self._spent():
                self.partial.append(f"{node}: skipped, the token budget was used up")
                return None
            started = time.monotonic()
            try:
                reply = await llm.structured(schema, messages)
            except LLMFailed as exc:
                self.usage = self.usage + exc.usage
                self.partial.append(f"{node}: {exc.message}")
                self.trace.append(
                    TraceEntry(
                        node=node, summary=f"failed: {exc.message}", duration_ms=_ms(started)
                    )
                )
                return None
        self.usage = self.usage + reply.usage
        self.trace.append(
            TraceEntry(
                node=node,
                summary=_summary(reply.value),
                duration_ms=_ms(started),
                input_tokens=reply.usage.input_tokens,
                output_tokens=reply.usage.output_tokens,
                thinking_tokens=reply.usage.thinking_tokens,
                calls=reply.usage.calls,
            )
        )
        return reply.value


def _as_draft(step: Step, alias_of: Mapping[str, str], book: EvidenceBook) -> DraftStep:
    """An earlier step as if a planner had proposed it, citing this run's evidence ids. Evidence
    no longer in the index is left out; the validator checks the rest again."""
    evidence = [book.at(e.path, e.start_line) for e in step.evidence]
    return DraftStep(
        change_ids=[alias_of.get(c, c) for c in step.change_ids],
        layer=step.layer,
        action=step.action,
        path=step.target.path,
        symbol=step.target.symbol,
        title=step.title,
        description=step.description,
        rationale=step.rationale,
        evidence=[e.id for e in evidence if e is not None],
        code_language=step.code_sketch.language if step.code_sketch else "text",
        code_sketch=step.code_sketch.content if step.code_sketch else "",
        acceptance_criteria=list(step.acceptance_criteria),
        checklist_items=list(step.checklist_items),
        confidence=step.confidence,
    )


def _missing_items(assembly: Assembly) -> list[Finding]:
    """Checklist items no step addresses and no accepted reason excuses."""
    return [
        Finding(
            severity="high",
            message=f"Nothing addresses {c.item_id} ({c.text}) for {c.change_id}. Add the step.",
            layer=c.layer,
        )
        for c in assembly.coverage
        if c.status == "missing"
    ]


_ITEM_ID = re.compile(rf"\b({'|'.join(LAYER_ORDER)})\.[a-z_]+\b")


def _finding_layers(finding: ReviewFinding, assembly: Assembly) -> set[str]:
    """Who has to fix a finding: the layer it names, else the layers of its steps, else the layers
    of the checklist items in its text. A high finding without a layer used to reach nobody."""
    if finding.layer is not None:
        return {finding.layer}
    steps = {s.layer for s in assembly.steps if s.id in finding.step_ids}
    return set(steps) or set(_ITEM_ID.findall(finding.message))


def _with_latest(folder: str, inventory: Inventory) -> str:
    latest = inventory.latest_files(folder)
    return f"{folder} (latest: {', '.join(latest)})" if latest else folder


def _bare_marker(change: Change) -> bool:
    kind = str(change.details.get("activity_type") or "")
    return (
        change.type in _MARKER_TYPES and kind.endswith("Event") and not change.details.get("notes")
    )


def _group_name(group: tuple[PlanLayer, ...]) -> str:
    return "+".join(group)


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _summary(value: BaseModel) -> str:
    if isinstance(value, AnalystAnswer):
        return f"{len(value.items)} items, {len(value.not_applicable)} not applicable"
    if isinstance(value, PlannerAnswer):
        return f"{len(value.steps)} steps"
    if isinstance(value, ReviewAnswer):
        high = sum(f.severity == "high" for f in value.findings)
        return f"{len(value.findings)} findings, {high} high"
    return type(value).__name__
