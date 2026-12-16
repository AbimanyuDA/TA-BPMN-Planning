import asyncio
from dataclasses import replace
from typing import Any

import pytest

from app.agents.planner.answers import (
    AnalystAnswer,
    DraftStep,
    ImpactItem,
    NotNeeded,
    PlannerAnswer,
    ReviewAnswer,
    ReviewFinding,
)
from app.agents.planner.graph import (
    MAX_CONCURRENT_CALLS,
    MAX_EVIDENCE_PER_GROUP,
    Models,
    PlannerAgent,
    PlanningInputs,
)
from app.llm.base import LLMFailed
from app.plans.context import TaskRef
from app.plans.evidence import ChangeContext, EvidenceBook
from app.plans.models import Evidence
from tests.fakes import ScriptedLLM
from tests.unit.test_plan_assemble import INSERT, INVENTORY

API_FILE = "backend/internal/purchasing/adapter/http/handler.go"
LAYER_FILE = {
    "api": API_FILE,
    "db": "backend/migrations/000005_operations.up.sql",
    "ui": "frontend/features/purchasing/purchase-request-panel.tsx",
}


def inputs(budget: int = 1_000_000) -> PlanningInputs:
    book = EvidenceBook()
    evidence = book.add(
        Evidence(
            id="",
            path=API_FILE,
            start_line=37,
            end_line=47,
            quote="func prAction()",
            kind="baseline",
            layer="api",
        )
    )
    context = ChangeContext(INSERT, (TaskRef("X", "Check budget", "new", False),), (evidence,))
    return PlanningInputs(
        process="Procure-to-Pay",
        language="id",
        changes=(INSERT,),
        contexts={INSERT.id: context},
        gateway_notes={},
        inventory=INVENTORY,
        book=book,
        token_budget=budget,
    )


def step(layer: str, title: str) -> DraftStep:
    return DraftStep(
        change_ids=["C1"],
        layer=layer,  # type: ignore[arg-type]
        action="MODIFY",
        path=LAYER_FILE[layer],
        title=title,
        description="...",
        rationale="...",
        evidence=["E1"],
        code_language="go",
        code_sketch="// change",
        checklist_items=[],
        confidence=0.8,
    )


class Script:
    """Answers by schema; the planner answers for whichever layers its prompt names."""

    def __init__(
        self, findings: list[ReviewFinding] | None = None, fail_group: str | None = None
    ) -> None:
        self.findings = findings or []
        self.fail_group = fail_group
        self.planned: list[str] = []
        self.reviews = 0
        self.analysed = 0

    def __call__(self, schema: Any, messages: list[Any]) -> Any:
        system = messages[0].content
        if schema is AnalystAnswer:
            self.analysed += 1
            return AnalystAnswer(
                items=[
                    ImpactItem(
                        layer="api", action="MODIFY", path=API_FILE, reason="r", evidence=["E1"]
                    )
                ],
                not_applicable=[NotNeeded(checklist_item="style.screen", reason="Reuses styles")],
            )
        if schema is PlannerAnswer:
            layers = system.split("layers (")[1].split(")")[0]
            self.planned.append(layers)
            if self.fail_group and layers == self.fail_group:
                return LLMFailed("quota exceeded")
            steps = [
                step(layer, f"{layer} step") for layer in layers.split(", ") if layer in LAYER_FILE
            ]
            return PlannerAnswer(steps=steps)
        self.reviews += 1
        return ReviewAnswer(
            summary="Ringkasan.", findings=self.findings if self.reviews == 1 else []
        )


def models(script: Script) -> Models:
    llm = ScriptedLLM(script)
    return Models(analyst=llm, planner=llm, reviewer=llm)


async def test_a_run_analyses_plans_every_group_and_reviews() -> None:
    script = Script()

    result = await PlannerAgent(inputs(), models(script), lambda *_: None).run()

    # INSERT's checklist has nothing for the tests, so that group is not called.
    assert sorted(script.planned) == ["api, usecase", "db, state", "ui, style"]
    assert [s.layer for s in result.assembly.steps] == ["db", "api", "ui"]
    assert result.review and result.review.summary == "Ringkasan."
    nodes = [t.node for t in result.trace]
    assert nodes[0] == "analyse C1" and nodes[-1] == "review" and "validate" in nodes
    assert result.usage.calls == 5 and not result.partial_reasons


async def test_a_high_finding_sends_its_group_back_once() -> None:
    finding = ReviewFinding(severity="high", message="No permission check for Admin", layer="api")
    script = Script(findings=[finding])

    result = await PlannerAgent(inputs(), models(script), lambda *_: None).run()

    assert script.planned.count("api, usecase") == 2 and script.planned.count("ui, style") == 1
    assert script.reviews == 2 and result.review and result.review.findings == []


async def test_the_token_budget_stops_further_calls() -> None:
    script = Script()

    result = await PlannerAgent(inputs(budget=100), models(script), lambda *_: None).run()

    assert result.usage.calls == 1  # the analyst used the budget; nothing else ran
    assert any("token budget" in reason for reason in result.partial_reasons)


async def test_one_failing_group_leaves_the_others_in_the_plan() -> None:
    script = Script(fail_group="ui, style")

    result = await PlannerAgent(inputs(), models(script), lambda *_: None).run()

    assert [s.layer for s in result.assembly.steps] == ["db", "api"]
    # The missing screen sends the group back once; it fails again and the plan stays partial.
    assert set(result.partial_reasons) == {"plan ui+style: quota exceeded"}


@pytest.mark.parametrize("language", ["id", "en"])
async def test_prompts_name_the_plan_language(language: str) -> None:
    llm = ScriptedLLM(Script())
    agent = PlannerAgent(
        PlanningInputs(**{**inputs().__dict__, "language": language}),
        Models(llm, llm, llm),
        lambda *_: None,
    )

    await agent.run()

    expected = "Indonesian" if language == "id" else "English"
    assert all(expected in call[0].content for call in llm.calls)


async def test_a_value_the_database_refuses_sends_the_data_layer_back() -> None:
    plan_inputs = inputs()
    plan_inputs.book.add(
        Evidence(
            id="",
            path="backend/migrations/000005_operations.up.sql",
            start_line=1,
            end_line=3,
            quote="CREATE TABLE purchase_requests (\n status text CHECK(status IN('DRAFT')),\n);",
            kind="graph",
            layer="db",
        )
    )

    class WritesNewStatus(Script):
        def __call__(self, schema: Any, messages: list[Any]) -> Any:
            value = super().__call__(schema, messages)
            if schema is PlannerAnswer and isinstance(value, PlannerAnswer):
                for s in value.steps:
                    s.code_sketch = 'd.Status = "BUDGET_CHECKED"'
            return value

    script = WritesNewStatus()

    result = await PlannerAgent(plan_inputs, models(script), lambda *_: None).run()

    assert script.planned.count("db, state") == 2
    assert result.contract_findings and "BUDGET_CHECKED" in result.contract_findings[0].message


class SlowLLM(ScriptedLLM):
    """Takes a moment to answer, so concurrent calls overlap as they do against a real API."""

    async def structured(self, schema: Any, messages: Any) -> Any:
        await asyncio.sleep(0.01)
        return await super().structured(schema, messages)


def many_changes(count: int, budget: int) -> PlanningInputs:
    base = inputs(budget)
    changes = tuple(replace(INSERT, id=f"INSERT_TASK:X{i}") for i in range(count))
    contexts = {c.id: replace(base.contexts[INSERT.id], change=c) for c in changes}
    return replace(base, changes=changes, contexts=contexts)


async def test_the_budget_holds_when_calls_run_at_the_same_time() -> None:
    llm = SlowLLM(Script())

    # Each call costs 150 tokens; 12 analysts would cost 1800.
    result = await PlannerAgent(many_changes(12, 400), Models(llm, llm, llm), lambda *_: None).run()

    assert result.usage.calls <= 3 + MAX_CONCURRENT_CALLS - 1
    assert any("token budget" in r for r in result.partial_reasons)


async def test_a_skipped_second_review_keeps_the_first() -> None:
    finding = ReviewFinding(severity="high", message="No permission check", layer="api")
    script = Script(findings=[finding])

    # Analyst, 3 planners and a review cost 750 tokens; the replan reaches 900, past 850, so the
    # second review is skipped.
    result = await PlannerAgent(inputs(budget=850), models(script), lambda *_: None).run()

    assert result.review is not None and result.review.summary == "Ringkasan."
    assert "review: the replanned steps were not reviewed again" in result.partial_reasons


def test_cited_evidence_is_shown_first_whatever_the_cap() -> None:
    plan_inputs = inputs()
    for n in range(40):
        plan_inputs.book.add(
            Evidence(
                id="",
                path=f"backend/x{n}.go",
                start_line=1,
                end_line=2,
                quote="x",
                kind="exemplar",
                layer="api",
            )
        )
    agent = PlannerAgent(plan_inputs, models(Script()), lambda *_: None)
    analysis = AnalystAnswer(
        items=[
            ImpactItem(layer="api", action="MODIFY", path=API_FILE, reason="r", evidence=["E41"])
        ]
    )

    shown = agent._evidence_for(("api", "usecase"), {INSERT.id: analysis})

    assert shown[0].id == "E41" and len(shown) == MAX_EVIDENCE_PER_GROUP


async def test_single_shot_is_one_call_for_every_layer() -> None:
    script = Script()

    result = await PlannerAgent(
        replace(inputs(), variant="single-shot"), models(script), lambda *_: None
    ).run()

    assert script.planned == ["db, state, usecase, api, ui, style, test"]
    assert result.usage.calls == 1 and script.reviews == 0
    assert [s.layer for s in result.assembly.steps] == ["db", "api", "ui"]


async def test_no_review_skips_only_the_model_review() -> None:
    script = Script()

    result = await PlannerAgent(
        replace(inputs(), variant="no-review"), models(script), lambda *_: None
    ).run()

    assert script.reviews == 0 and result.review is None
    assert sorted(script.planned) == ["api, usecase", "db, state", "ui, style"]


class Recorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, float, str]] = []

    def __call__(self, stage: str, progress: float, message: str) -> None:
        self.events.append((stage, progress, message))

    def messages(self, stage: str) -> list[str]:
        return [m for s, _, m in self.events if s == stage]


async def test_progress_moves_as_each_layer_group_finishes() -> None:
    recorder = Recorder()

    await PlannerAgent(inputs(), models(Script()), recorder).run()

    values = [p for _, p, _ in recorder.events]
    assert values == sorted(values), "progress never goes back"
    planning = recorder.messages("planning")
    assert planning[0] == "Writing steps for db+state, api+usecase, ui+style"
    assert [m.split(" · ")[0] for m in planning[1:]] == [
        f"{n} of 3 groups written" for n in range(1, 4)
    ]
    assert planning[-1].endswith("all groups done")
    assert recorder.messages("analysing")[-1] == "1 of 1 changes analysed"


async def test_a_second_round_is_reported_as_fixing_with_its_groups() -> None:
    finding = ReviewFinding(severity="high", message="No permission check for Admin", layer="api")
    recorder = Recorder()

    await PlannerAgent(inputs(), models(Script(findings=[finding])), recorder).run()

    fixing = recorder.messages("fixing")
    assert fixing[0] == "Review found 1 issue; writing api+usecase again"
    assert fixing[-1] == "1 of 1 groups written · all groups done"
    stages = [s for s, _, _ in recorder.events]
    assert stages.index("fixing") > stages.index("reviewing")
    values = [p for _, p, _ in recorder.events]
    assert values == sorted(values)


async def test_an_event_that_only_marks_a_point_costs_no_analyst_call() -> None:
    from app.diff.changes import ChecklistItem

    marker = replace(
        INSERT,
        id="INSERT_TASK:EV",
        details={"activity_type": "intermediateThrowEvent"},
        checklist=(ChecklistItem("state.outcome", "state", "Status that records the outcome"),),
    )
    noted = replace(
        marker, id="INSERT_TASK:EV2", details={**marker.details, "notes": ["Kirim surel."]}
    )
    base = inputs()
    script = Script()
    planning = replace(
        base,
        changes=(INSERT, marker, noted),
        contexts={
            **base.contexts,
            marker.id: replace(base.contexts[INSERT.id], change=marker),
            noted.id: replace(base.contexts[INSERT.id], change=noted),
        },
    )

    result = await PlannerAgent(planning, models(script), lambda *_: None).run()

    assert script.analysed == 2  # the real step and the event with a note, not the bare event
    skipped = result.analyses[marker.id]
    assert [n.checklist_item for n in skipped.not_applicable] == ["state.outcome"]
    assert "penanda" in skipped.not_applicable[0].reason  # the plan is in Indonesian
    entry = next(t for t in result.trace if t.node == "analyse C2")
    assert entry.calls == 0 and "no model call" in entry.summary


async def test_a_change_with_nothing_to_check_costs_no_call_at_all() -> None:
    # A call activity: its code belongs to the process it calls, so its checklist is empty.
    call = replace(
        INSERT, id="ACTIVITY_ADDED:L0-03", details={"activity_type": "callActivity"}, checklist=()
    )
    base = inputs()
    script = Script()
    planning = replace(
        base,
        changes=(call,),
        contexts={call.id: replace(base.contexts[INSERT.id], change=call)},
    )

    result = await PlannerAgent(planning, models(script), lambda *_: None).run()

    assert (script.analysed, script.planned, script.reviews) == (0, [], 0)
    assert result.assembly.steps == [] and result.usage.calls == 0
    assert any("no model call" in t.summary for t in result.trace if t.node == "plan")


async def test_the_review_is_shown_the_items_the_analyst_ruled_out() -> None:
    script = Script()
    seen: list[str] = []

    def recording(schema: Any, messages: list[Any]) -> Any:
        if schema is ReviewAnswer:
            seen.append(messages[-1].content)
        return script(schema, messages)

    llm = ScriptedLLM(recording)
    await PlannerAgent(inputs(), Models(llm, llm, llm), lambda *_: None).run()

    assert any("style.screen: Reuses styles" in text for text in seen)


async def test_a_high_finding_without_a_layer_goes_to_the_layers_of_its_steps() -> None:
    # S2 is the api step: steps are numbered in plan order, db first.
    finding = ReviewFinding(severity="high", message="Salah.", step_ids=["S2"], layer=None)
    script = Script(findings=[finding])

    await PlannerAgent(inputs(), models(script), lambda *_: None).run()

    assert script.planned.count("api, usecase") == 2


async def test_a_high_finding_that_names_only_an_item_goes_to_its_layer() -> None:
    finding = ReviewFinding(severity="high", message="api.endpoint belum ada.", layer=None)
    script = Script(findings=[finding])

    await PlannerAgent(inputs(), models(script), lambda *_: None).run()

    assert script.planned.count("api, usecase") == 2


def _plan_prompts(llm: ScriptedLLM) -> list[tuple[str, str]]:
    """The layers and the text of every planner prompt, in the order they were sent."""
    return [
        (m[0].content.split("layers (")[1].split(")")[0], m[1].content)
        for m in llm.calls
        if "layers (" in m[0].content
    ]


async def test_each_group_reads_the_steps_written_before_it() -> None:
    # Written at the same time, the database named a status the use case spelled differently.
    llm = ScriptedLLM(Script())

    await PlannerAgent(inputs(), Models(llm, llm, llm), lambda *_: None).run()

    prompts = _plan_prompts(llm)
    assert [layers for layers, _ in prompts] == ["db, state", "api, usecase", "ui, style"]
    db, api, ui = (text for _, text in prompts)
    assert "Steps of the other layers" not in db
    assert "db step" in api and "ui step" not in api
    assert "db step" in ui and "api step" in ui


async def test_a_group_written_again_reads_every_other_group() -> None:
    finding = ReviewFinding(severity="high", message="Status differs", layer="db")
    llm = ScriptedLLM(Script(findings=[finding]))

    await PlannerAgent(inputs(), Models(llm, llm, llm), lambda *_: None).run()

    again = [text for layers, text in _plan_prompts(llm)[3:] if layers == "db, state"]
    assert again and "api step" in again[0] and "ui step" in again[0]
