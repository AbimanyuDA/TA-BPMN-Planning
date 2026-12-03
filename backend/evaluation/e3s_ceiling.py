"""How high the E3-S judge scores a plan that cannot be incomplete.

The oracle plan has one step per key point, written from the point and its evidence in the
reference implementation. Whatever it loses (a point scored 0.5, a step called unneeded) the
judge loses on every plan, so it bounds what any planner can reach under this judge. Each
scenario is judged several times, because the judge does not give the same answer every time.
"""

from typing import Any

from app.llm.base import LLM
from evaluation.e3s import SCENARIOS
from evaluation.e3s_judge import Judgement, _key_points, _stats, messages, plan_scores


def oracle_plan(scenario: str) -> dict[str, Any]:
    steps = []
    for index, point in enumerate(_key_points(scenario), start=1):
        evidence = str(point.get("bukti") or "")
        path = evidence.split()[0] if evidence else f"{point['layer']}/(rujukan)"
        steps.append(
            {
                "id": f"S{index}",
                "layer": point["layer"],
                "action": "MODIFY",
                "target": {"path": path, "symbol": None},
                "title": point["poin"],
                "description": f"{point['poin']}. Seperti pada implementasi rujukan: {evidence}.",
                "acceptance_criteria": [],
            }
        )
    return {"steps": steps}


async def ceiling(
    llm: LLM, scenarios: tuple[str, ...] = SCENARIOS, repeats: int = 3
) -> dict[str, Any]:
    rows = []
    judgements = []
    for scenario in scenarios:
        points = _key_points(scenario)
        plan = oracle_plan(scenario)
        scores = []
        for run in range(1, repeats + 1):
            reply = await llm.structured(Judgement, messages(scenario, plan))
            judgement = reply.value.model_dump()
            judgements.append({"scenario": scenario, "run": run, **judgement})
            scores.append(plan_scores(points, judgement))
        rows.append(
            {
                "scenario": scenario,
                "runs": repeats,
                **{
                    metric: _stats([s[metric] for s in scores])
                    for metric in ("recall", "recall_strict", "precision", "recall_stack")
                },
            }
        )
    return {"per_scenario": rows, "judgements": judgements}
