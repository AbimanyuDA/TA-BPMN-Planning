"""With the graph against without it, for the app: how changes are read, and the plans that follow.

- detection: the stack scenarios of E2-S read as XML text, as a list of elements, as a graph
  without stack labels and as the graph of this work (`evaluation.representations`);
- plans: E3-S plans of full and generic mode (graph) next to the plans a model wrote from the XML
  diff or the element list (no graph, docs/plans/m23-plan-tanpa-graf.md), scored from the stored
  judgements as in `stack_eval`.

A scenario counts in an iteration only when every mode has judged plans there, so all modes are
compared on the same scenarios. Iterations are never pooled: their planner rules differ. Nor are
held-out scenarios and the ones the rules were revised on, except in v3, which was reported so.
"""

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.reports.llm_reference import project_slug
from app.reports.stack_eval import (
    _SCENARIO_ID,
    METRICS,
    Prf,
    StackEvalMissing,
    Stat,
    _json,
    _key_points,
    _p,
    _stat,
    stack_dir,
)

MODES = ("full", "generic", "text", "elements")
BASELINES = MODES[1:]
REPRESENTATIONS = {"text": False, "elements": False, "graph_generic": True, "graph_tau": True}
POOLED = ("v3",)
Part = Literal["all", "held_out", "extra", "development"]
_ITERATION = re.compile(r"^v\d{1,2}$")
_RUN = re.compile(rf"^({'|'.join(MODES)})-\d{{1,2}}$")
_HEADING = re.compile(r"^#\s*(?:Tugas untuk implementor:\s*)?(.+)$", re.MULTILINE)


class Representation(BaseModel):
    name: str
    graph: bool
    score: Prf
    items: int  # lines or changes a reader has to go through
    score_new_ids: Prf  # the same drafts with every id regenerated
    items_new_ids: int


class Detection(BaseModel):
    scenarios: int
    changes: int
    representations: list[Representation]


class ModeMetric(BaseModel):
    metric: str
    modes: dict[str, Stat]
    p: dict[str, float | None]  # full mode against each other mode, Mann-Whitney U, two-sided


class ComparedScenario(BaseModel):
    id: str
    title: str
    held_out: bool  # its key was locked and the rules were not revised on it
    metrics: list[ModeMetric]


class Cost(BaseModel):
    tokens: int  # read and written, mean per plan
    seconds: float


class ComparedPlans(BaseModel):
    iteration: str
    part: Part
    judge: str
    plans_per_mode: dict[str, int]
    cost: dict[str, Cost]
    metrics: list[ModeMetric]
    scenarios: list[ComparedScenario]


class GraphComparison(BaseModel):
    detection: Detection
    plans: list[ComparedPlans]


def comparison_for_project(eval_root: Path, root_path: str) -> GraphComparison:
    folder = stack_dir(eval_root, root_path)
    if folder is None:
        raise StackEvalMissing(f"No stack case study for {project_slug(root_path)}.")
    return load_graph_comparison(folder)


def load_graph_comparison(folder: Path) -> GraphComparison:
    return GraphComparison(detection=detection(folder), plans=plans_with_and_without(folder))


def detection(folder: Path) -> Detection:
    from evaluation import representations, stacks

    result = representations.run(stacks.load(folder))
    original, regenerated = result["summary"], result["regenerated"]
    return Detection(
        scenarios=len(result["scenarios"]),
        changes=sum(s["expected"] for s in result["scenarios"]),
        representations=[
            Representation(
                name=name,
                graph=graph,
                score=Prf(**original[name]),
                items=original[name]["items"],
                score_new_ids=Prf(**regenerated[name]),
                items_new_ids=regenerated[name]["items"],
            )
            for name, graph in REPRESENTATIONS.items()
        ],
    )


def plans_with_and_without(folder: Path) -> list[ComparedPlans]:
    root = folder / "e3s"
    if not root.is_dir():
        return []
    scenarios = sorted(p for p in root.iterdir() if _SCENARIO_ID.match(p.name))
    names = {
        p.name for s in scenarios for p in (s / "penilaian").glob("v*") if _ITERATION.match(p.name)
    }
    return [
        group
        for name in sorted(names, key=lambda n: int(n[1:]))
        for part, members in _parts(scenarios, name)
        if (group := _group(members, name, part)) is not None
    ]


def _parts(scenarios: list[Path], iteration: str) -> list[tuple[Part, list[Path]]]:
    """The extra test (docs/plans/m26-uji-tambahan.md) is held out too but reported on its own, so
    it neither joins the main held-out question nor counts as development."""
    if iteration in POOLED:
        return [("all", scenarios)]
    held_out = _held_out(iteration)
    extra = _extra(iteration)
    return [
        ("held_out", [s for s in scenarios if s.name in held_out]),
        ("extra", [s for s in scenarios if s.name in extra]),
        ("development", [s for s in scenarios if s.name not in held_out + extra]),
    ]


def _held_out(iteration: str) -> tuple[str, ...]:
    from evaluation.e3s import HELD_OUT_BY_ITERATION

    return HELD_OUT_BY_ITERATION.get(iteration, ())


def _extra(iteration: str) -> tuple[str, ...]:
    from evaluation.e3s import EXTRA_BY_ITERATION

    return EXTRA_BY_ITERATION.get(iteration, ())


def _group(scenarios: list[Path], iteration: str, part: Part) -> ComparedPlans | None:
    held_out = _held_out(iteration) + _extra(iteration)
    rows = {s: _scored(s, iteration) for s in scenarios}
    compared = {s: r for s, r in rows.items() if {x["mode"] for x in r} == set(MODES)}
    every = [r for scored in compared.values() for r in scored]
    if not every:
        return None
    return ComparedPlans(
        iteration=iteration,
        part=part,
        judge=next((r["judge"] for r in every if r["judge"]), ""),
        plans_per_mode={m: sum(1 for r in every if r["mode"] == m) for m in MODES},
        cost=_costs(every),
        metrics=_metrics(every),
        scenarios=[
            ComparedScenario(
                id=s.name, title=_title(s), held_out=s.name in held_out, metrics=_metrics(scored)
            )
            for s, scored in compared.items()
        ],
    )


def _scored(scenario: Path, iteration: str) -> list[dict[str, Any]]:
    from evaluation.e3s_judge import plan_scores

    paths = sorted((scenario / "penilaian" / iteration).glob("*.json"))
    judged = [(p.stem, _json(p)) for p in paths if _RUN.match(p.stem)]
    if not judged:
        return []
    points = _key_points(scenario)
    return [
        {
            "mode": run.rsplit("-", 1)[0],
            "judge": judgement.get("penilai", ""),
            "cost": _cost(scenario / "plans" / iteration / f"{run}.json"),
            **plan_scores(points, judgement),
        }
        for run, judgement in judged
    ]


def _cost(path: Path) -> Cost | None:
    """Planner runs keep their usage under `run`; plans without the graph at the top."""
    if not path.is_file():
        return None
    plan = _json(path)
    if run := plan.get("run"):
        tokens = run["input_tokens"] + run["output_tokens"]
        return Cost(tokens=tokens, seconds=run["latency_ms"] / 1000)
    return Cost(tokens=plan["tokens"], seconds=plan["seconds"])


def _costs(rows: list[dict[str, Any]]) -> dict[str, Cost]:
    out = {}
    for mode in MODES:
        costs = [r["cost"] for r in rows if r["mode"] == mode and r["cost"] is not None]
        if costs:
            out[mode] = Cost(
                tokens=round(sum(c.tokens for c in costs) / len(costs)),
                seconds=round(sum(c.seconds for c in costs) / len(costs), 1),
            )
    return out


def _metrics(rows: list[dict[str, Any]]) -> list[ModeMetric]:
    out = []
    for metric in METRICS:
        values = {m: [r[metric] for r in rows if r["mode"] == m] for m in MODES}
        out.append(
            ModeMetric(
                metric=metric,
                modes={m: _stat(v) for m, v in values.items()},
                p={m: _p(values["full"], values[m]) for m in BASELINES},
            )
        )
    return out


def _title(scenario: Path) -> str:
    """The task's heading: "# Tugas untuk implementor: kalender tim (XOR-AND)"."""
    path = scenario / "01-tugas.md"
    found = _HEADING.search(path.read_text(encoding="utf-8")) if path.is_file() else None
    if found is None:
        return scenario.name
    title = found.group(1).strip()
    return title[:1].upper() + title[1:]
