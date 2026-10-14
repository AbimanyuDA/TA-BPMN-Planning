from dataclasses import replace

from app.agents.planner.answers import AnalystAnswer, PlannerAnswer, ReviewAnswer
from app.agents.planner.graph import PlannerAgent, PlannerRevision
from app.plans.models import ChecklistCoverage, Evidence, StepTarget
from tests.fakes import ScriptedLLM
from tests.plan_builders import make_step
from tests.unit.test_plan_assemble import INSERT
from tests.unit.test_planner_agent import API_FILE, LAYER_FILE, Script, inputs, models

CONSTRAINT = "Tolak pengajuan bila anggaran habis, jangan hanya memberi peringatan."


def previous() -> tuple:  # type: ignore[type-arg]
    old_evidence = Evidence(
        id="E7",  # the id of the earlier run; this run numbers it again
        path=API_FILE,
        start_line=37,
        end_line=47,
        quote="func prAction()",
        kind="baseline",
        layer="api",
    )
    return (
        make_step(
            "S1", "db", LAYER_FILE["db"], change_ids=(INSERT.id,), checklist_items=("db.schema",)
        ),
        make_step(
            "S2",
            "api",
            API_FILE,
            change_ids=(INSERT.id,),
            evidence=(old_evidence,),
            target=StepTarget(path=API_FILE, symbol="prAction"),
            checklist_items=("api.endpoint",),
        ),
        make_step(
            "S3", "ui", LAYER_FILE["ui"], change_ids=(INSERT.id,), checklist_items=("ui.screen",)
        ),
    )


def revision(layers: tuple = ("api",)) -> PlannerRevision:  # type: ignore[type-arg]
    return PlannerRevision(
        previous=previous(),
        coverage=(
            ChecklistCoverage(
                change_id=INSERT.id,
                item_id="style.screen",
                layer="style",
                text="Styles for that screen",
                status="not_applicable",
                reason="Reuses the panel's styles.",
            ),
        ),
        constraints=(CONSTRAINT,),
        layers=layers,
    )


async def test_a_revision_plans_only_the_touched_groups_and_keeps_the_rest() -> None:
    script = Script()

    result = await PlannerAgent(
        replace(inputs(), revision=revision()), models(script), lambda *_: None
    ).run()

    assert script.planned == ["api, usecase"]
    by_layer = {s.layer: s for s in result.assembly.steps}
    assert set(by_layer) == {"db", "api", "ui"}
    assert by_layer["db"].title == f"Change {LAYER_FILE['db']}"  # kept as it was
    assert by_layer["api"].title == "api step"  # written again
    assert not any(t.node.startswith("analyse") for t in result.trace)
    assert any(t.node == "keep" for t in result.trace)


async def test_kept_steps_keep_their_evidence_under_this_runs_ids() -> None:
    result = await PlannerAgent(
        replace(inputs(), revision=revision(layers=("ui",))), models(Script()), lambda *_: None
    ).run()

    api = next(s for s in result.assembly.steps if s.layer == "api")
    assert [e.id for e in api.evidence] == ["E1"]
    assert api.target.symbol == "prAction"


async def test_reasons_given_before_still_excuse_their_items() -> None:
    result = await PlannerAgent(
        replace(inputs(), revision=revision()), models(Script()), lambda *_: None
    ).run()

    style = next(c for c in result.assembly.coverage if c.item_id == "style.screen")
    assert style.status == "not_applicable"
    assert style.reason == "Reuses the panel's styles."


async def test_the_constraint_and_the_previous_steps_reach_the_planner_and_the_reviewer() -> None:
    llm = ScriptedLLM(Script())
    agent = PlannerAgent(
        replace(inputs(), revision=revision()),
        type(models(Script()))(analyst=llm, planner=llm, reviewer=llm),
        lambda *_: None,
    )

    await agent.run()

    planner_prompt = next(c for c in llm.calls if "layers (" in c[0].content)[-1].content
    review_prompt = llm.calls[-1][-1].content
    assert CONSTRAINT in planner_prompt and CONSTRAINT in review_prompt
    assert "func A() {}" in planner_prompt  # the previous sketch, to keep what was fine
    assert "[S2] api MODIFY" in planner_prompt


async def test_a_revision_without_layers_plans_every_group() -> None:
    script = Script()

    await PlannerAgent(
        replace(inputs(), revision=revision(layers=())), models(script), lambda *_: None
    ).run()

    assert sorted(script.planned) == ["api, usecase", "db, state", "test", "ui, style"]


async def test_the_analyst_is_never_asked_during_a_revision() -> None:
    asked: list[object] = []

    def script(schema: object, messages: list) -> object:  # type: ignore[type-arg]
        asked.append(schema)
        if schema is PlannerAnswer:
            return PlannerAnswer()
        return ReviewAnswer(summary="Ringkasan.")

    llm = ScriptedLLM(script)
    await PlannerAgent(
        replace(inputs(), revision=revision()),
        type(models(Script()))(analyst=llm, planner=llm, reviewer=llm),
        lambda *_: None,
    ).run()

    assert AnalystAnswer not in asked


async def test_a_failed_call_keeps_the_earlier_steps_of_its_group() -> None:
    script = Script(fail_group="api, usecase")

    result = await PlannerAgent(
        replace(inputs(), revision=revision()), models(script), lambda *_: None
    ).run()

    api = next(s for s in result.assembly.steps if s.layer == "api")
    assert api.title == f"Change {API_FILE}"
    assert any("kept the earlier steps" in r for r in result.partial_reasons)


async def test_the_planner_also_sees_the_users_own_words_for_the_newest_rule() -> None:
    llm = ScriptedLLM(Script())
    words = "Request lama tetap bisa di-approve; hanya request baru yang wajib dicek."
    agent = PlannerAgent(
        replace(inputs(), revision=replace(revision(), message=words)),
        type(models(Script()))(analyst=llm, planner=llm, reviewer=llm),
        lambda *_: None,
    )

    await agent.run()

    planner_prompt = next(c for c in llm.calls if "layers (" in c[0].content)[-1].content
    assert words in planner_prompt and words in llm.calls[-1][-1].content
