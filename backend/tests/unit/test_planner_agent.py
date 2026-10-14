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
from app.agents.planner.graph import MAX_CONCURRENT_CALLS, Models, PlannerAgent, PlanningInputs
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

    def __call__(self, schema: Any, messages: list[Any]) -> Any:
        system = messages[0].content
        if schema is AnalystAnswer:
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

    assert sorted(script.planned) == ["api, usecase", "db, state", "test", "ui, style"]
    assert [s.layer for s in result.assembly.steps] == ["db", "api", "ui"]
    assert result.review and result.review.summary == "Ringkasan."
    nodes = [t.node for t in result.trace]
    assert nodes[0] == "analyse C1" and nodes[-1] == "review" and "validate" in nodes
    assert result.usage.calls == 6 and not result.partial_reasons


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

    # Analyst, 4 planners and a review cost 900 tokens; the replan passes 1000, so the second
    # review is skipped.
    result = await PlannerAgent(inputs(budget=1000), models(script), lambda *_: None).run()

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

    assert shown[0].id == "E41" and len(shown) == 30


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
    assert sorted(script.planned) == ["api, usecase", "db, state", "test", "ui, style"]
