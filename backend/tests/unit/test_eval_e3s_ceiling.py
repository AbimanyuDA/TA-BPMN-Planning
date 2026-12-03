"""The judge's ceiling: a plan with one step per key point should score 1 everywhere, so what it
loses there the judge loses on every plan."""

from typing import Any

from evaluation.e3s import SCENARIOS
from evaluation.e3s_ceiling import ceiling, oracle_plan
from evaluation.e3s_judge import Judgement, PointScore, StepVerdict, _key_points
from tests.fakes import ScriptedLLM


def test_the_oracle_plan_has_one_step_per_key_point_in_its_layer() -> None:
    scenario = SCENARIOS[0]
    points = _key_points(scenario)
    plan = oracle_plan(scenario)

    assert len(plan["steps"]) == len(points)
    for step, point in zip(plan["steps"], points, strict=True):
        assert step["layer"] == point["layer"]
        assert point["poin"] in step["description"]
        assert step["target"]["path"]


def _perfect(schema: Any, messages: list[Any]) -> Judgement:
    text = messages[-1].content
    listed = [line for line in text.splitlines() if line.startswith("- ") and "[" in line]
    points = [line.split()[1] for line in listed]
    point_ids = [p for p in points if not p.startswith("S")]
    step_ids = [p for p in points if p.startswith("S")]
    return Judgement(
        points=[PointScore(id=p, score="1", steps=["S1"], reason="ok") for p in point_ids],
        steps=[StepVerdict(id=s, verdict="sesuai", reason="ok") for s in step_ids],
    )


async def test_a_judge_that_credits_everything_gives_a_ceiling_of_one() -> None:
    llm = ScriptedLLM(_perfect)

    result = await ceiling(llm, scenarios=SCENARIOS[:1], repeats=2)

    (row,) = result["per_scenario"]
    assert row["runs"] == 2
    assert row["recall"]["mean"] == 1.0 and row["recall_stack"]["mean"] == 1.0
    assert row["precision"]["mean"] == 1.0
    assert len(llm.calls) == 2
