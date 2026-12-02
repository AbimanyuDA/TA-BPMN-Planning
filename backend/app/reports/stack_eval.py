"""The stack experiments of M14 (E1-S, E2-S, E3-S) for the app, computed on every read.

    eval/ground_truth/<project>/studi-kasus-stack/
        kunci.json                    models, scenarios, τ and stack changes (E1-S, E2-S)
        e3s/<scenario>/kunci.json     key points of the reference implementation
        e3s/<scenario>/plans/         plans per run, <mode>-<n>.json; v1/ for the first iteration
        e3s/<scenario>/penilaian/     the judge's verdicts per run, same names

E1-S and E2-S run the experiment code itself (`evaluation.stacks`): deterministic, about 0.1 s.
E3-S scores the stored judgements with `evaluation.e3s_judge.plan_scores`, the same function the
command line uses, so the page and the written report cannot disagree. Both are imported where
they are used: the evaluation package is for research, and the app starts without it.
"""

import json
import re
import statistics
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from scipy.stats import mannwhitneyu

from app.core.errors import AppError, InvalidInput, NotFound
from app.reports.llm_reference import project_slug

CASE_DIR = "studi-kasus-stack"
MODES = ("full", "generic")
KINDS = ("XOR-OR", "AND-OR", "XOR-AND")
LAYERS = ("db", "state", "usecase", "api", "ui", "style", "test")
METRICS = ("recall_stack", "f1", "recall", "precision", "recall_core", "recall_strict", "f1_strict")
ITERATIONS = {"v2": "penilaian", "v1": "penilaian/v1"}
_SCENARIO_ID = re.compile(r"^\d{2}-e3s-[a-z0-9-]{1,60}$")
_RUN_ID = re.compile(r"^(full|generic)-\d{1,2}$")

Iteration = Literal["v2", "v1"]


class StackEvalMissing(NotFound):
    code = "STACK_EVAL_MISSING"


class StackEvalInvalid(AppError):
    code = "STACK_EVAL_INVALID"


# --- what the API returns -----------------------------------------------------------------------


class Prf(BaseModel):
    tp: int
    fp: int
    fn: int
    precision: float | None
    recall: float | None
    f1: float | None


class StackChange(BaseModel):
    type: str
    gateway: str
    stack: str | None  # the kind of stack at that gateway, when the case study has one there
    from_kind: str | None = None
    to_kind: str | None = None


class CaseScenario(BaseModel):
    id: str
    title: str
    changes: list[StackChange]
    taus: int
    in_e3s: bool


class CaseStudy(BaseModel):
    process: str
    taus_by_kind: dict[str, int]
    scenarios: list[CaseScenario]


class E1s(BaseModel):
    models: int
    taus: int
    levels: dict[str, dict[str, Prf]]  # mode -> tau | label | partner
    per_stack: dict[str, dict[str, Prf]]  # mode -> stack kind


class E2sScenario(BaseModel):
    id: str
    expected: int
    full_found: int
    full_correct: int
    generic_found: int
    generic_reports: dict[str, int]


class E2s(BaseModel):
    summary: dict[str, Prf]
    per_type: dict[str, dict[str, Prf]]
    per_stack: dict[str, dict[str, Prf]]
    scenarios: list[E2sScenario]


class Stat(BaseModel):
    mean: float | None
    sd: float | None
    n: int


class MetricCompare(BaseModel):
    metric: str
    full: Stat
    generic: Stat
    p: float | None  # Mann-Whitney U, two-sided; None when a side has fewer than two plans


class LayerCompare(BaseModel):
    layer: str
    points: int
    full: Stat
    generic: Stat


class RunScore(BaseModel):
    run: str
    mode: str
    attempt: int
    recall: float | None
    recall_strict: float | None
    precision: float | None
    f1: float | None
    recall_stack: float | None
    recall_core: float | None
    steps: int
    verdicts: dict[str, int]


class ScenarioQuality(BaseModel):
    id: str
    title: str
    stack: str | None
    task: str
    points: int
    stack_points: int
    core_points: int
    metrics: list[MetricCompare]
    runs: list[RunScore]


class IterationQuality(BaseModel):
    id: Iteration
    judge: str
    plans_per_mode: dict[str, int]
    metrics: list[MetricCompare]
    layers: list[LayerCompare]
    scenarios: list[ScenarioQuality]


class PlanQuality(BaseModel):
    iterations: list[IterationQuality]


class StackReport(BaseModel):
    case: CaseStudy
    e1s: E1s
    e2s: E2s
    e3s: PlanQuality


class RunPoint(BaseModel):
    id: str
    layer: str
    kind: str
    stack: bool
    text: str
    evidence: str
    score: float
    steps: list[str]
    reason: str


class RunStep(BaseModel):
    id: str
    layer: str
    title: str
    verdict: str
    points: list[str]
    reason: str


class RunDetail(BaseModel):
    iteration: Iteration
    scenario: str
    run: str
    judge: str
    points: list[RunPoint]
    steps: list[RunStep]


# --- finding the case study ---------------------------------------------------------------------


def stack_dir(eval_root: Path, root_path: str) -> Path | None:
    """The case study a project sees: under its own slug, or under the slug without "-stack" (the
    clean copy of the app that the E3-S planner indexes)."""
    slug = project_slug(root_path)
    for name in dict.fromkeys((slug, slug.removesuffix("-stack"))):
        folder = eval_root / name / CASE_DIR
        if folder.is_dir():
            return folder
    return None


def report_for_project(eval_root: Path, root_path: str) -> StackReport:
    folder = stack_dir(eval_root, root_path)
    if folder is None:
        raise StackEvalMissing(f"No stack case study for {project_slug(root_path)}.")
    return load_stack_report(folder)


def run_for_project(
    eval_root: Path, root_path: str, iteration: str, scenario: str, run: str
) -> RunDetail:
    folder = stack_dir(eval_root, root_path)
    if folder is None:
        raise StackEvalMissing(f"No stack case study for {project_slug(root_path)}.")
    return load_run(folder, iteration, scenario, run)


def load_stack_report(folder: Path) -> StackReport:
    key = _json(folder / "kunci.json")
    return StackReport(
        case=case_study(key), e1s=_e1s(folder), e2s=_e2s(folder), e3s=plan_quality(folder)
    )


# --- case study, E1-S, E2-S ---------------------------------------------------------------------


def _stack_at(key: dict[str, Any]) -> dict[str, str]:
    kinds: dict[str, str] = {}
    taus = [t for m in key["model"].values() for t in m["tau"]]
    taus += [t for s in key["skenario"] for t in s["tau_draft"]]
    for t in taus:
        if t["sisi"] == "SPLIT":
            kinds.setdefault(t["dari"], t["jenis"])
    return kinds


def case_study(key: dict[str, Any]) -> CaseStudy:
    stack_at = _stack_at(key)
    model: list[dict[str, Any]] = next(
        (m["tau"] for path, m in key["model"].items() if "stack" in path), []
    )
    return CaseStudy(
        process=key["proses"],
        taus_by_kind={kind: sum(1 for t in model if t["jenis"] == kind) for kind in KINDS},
        scenarios=[
            CaseScenario(
                id=s["id"],
                title=s["judul"],
                changes=[
                    StackChange(
                        type=c["jenis"],
                        gateway=c["gateway"],
                        stack=stack_at.get(c["gateway"]),
                        from_kind=c.get("dari"),
                        to_kind=c.get("ke"),
                    )
                    for c in s["perubahan"]
                ],
                taus=len(s["tau_draft"]),
                in_e3s=bool(_SCENARIO_ID.match(s["id"])),
            )
            for s in key["skenario"]
        ],
    )


def _prf_map(scores: dict[str, Any]) -> dict[str, Prf]:
    return {name: Prf(**score) for name, score in scores.items()}


def _e1s(folder: Path) -> E1s:
    from evaluation import stacks

    result = stacks.run_e1s(stacks.load(folder))
    return E1s(
        models=result["models"],
        taus=result["summary"]["full"]["tau"]["tp"] + result["summary"]["full"]["tau"]["fn"],
        levels={mode: _prf_map(s) for mode, s in result["summary"].items()},
        per_stack={mode: _prf_map(s) for mode, s in result["per_stack"].items()},
    )


def _e2s(folder: Path) -> E2s:
    from evaluation import stacks

    result = stacks.run_e2s(stacks.load(folder))
    return E2s(
        summary={mode: Prf(**s) for mode, s in result["summary"].items()},
        per_type={mode: _prf_map(s) for mode, s in result["per_type"].items()},
        per_stack={mode: _prf_map(s) for mode, s in result["per_stack"].items()},
        scenarios=[
            E2sScenario(
                id=s["id"],
                expected=len(s["expected"]),
                full_found=len(s["full"]["found"]),
                full_correct=s["full"]["tp"],
                generic_found=len(s["generic"]["found"]),
                generic_reports=s["generic_reports"],
            )
            for s in result["scenarios"]
        ],
    )


# --- E3-S ---------------------------------------------------------------------------------------


def _stat(values: list[float | None]) -> Stat:
    present = [v for v in values if v is not None]
    if not present:
        return Stat(mean=None, sd=None, n=0)
    sd = statistics.stdev(present) if len(present) > 1 else 0.0
    return Stat(mean=round(statistics.fmean(present), 4), sd=round(sd, 4), n=len(present))


def _p(full: list[float | None], generic: list[float | None]) -> float | None:
    a = [v for v in full if v is not None]
    b = [v for v in generic if v is not None]
    if len(a) < 2 or len(b) < 2 or len(set(a + b)) < 2:
        return None
    return float(mannwhitneyu(a, b, alternative="two-sided").pvalue)


def _compare(runs: list[dict[str, Any]], read: Any) -> tuple[Stat, Stat, float | None]:
    full = [read(r) for r in runs if r["mode"] == "full"]
    generic = [read(r) for r in runs if r["mode"] == "generic"]
    return _stat(full), _stat(generic), _p(full, generic)


def _metrics(runs: list[dict[str, Any]]) -> list[MetricCompare]:
    out = []
    for metric in METRICS:
        full, generic, p = _compare(runs, lambda r, m=metric: r[m])
        out.append(MetricCompare(metric=metric, full=full, generic=generic, p=p))
    return out


def _key_points(scenario: Path) -> list[dict[str, Any]]:
    key = _json(scenario / "kunci.json")
    return [p for s in key["skenario"] for p in s["poin"]]


def _task(scenario: Path) -> str:
    path = scenario / "01-tugas.md"
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").split("---", 1)[-1].strip()


def _runs(scenario: Path, iteration: Iteration) -> list[tuple[str, dict[str, Any]]]:
    folder = scenario / ITERATIONS[iteration]
    paths = (
        sorted(p for p in folder.glob("*.json") if _RUN_ID.match(p.stem)) if folder.is_dir() else []
    )
    ordered = sorted(paths, key=lambda p: (p.stem.split("-")[0], int(p.stem.rsplit("-", 1)[1])))
    return [(p.stem, _json(p)) for p in ordered]


def _scenario_runs(
    scenario: Path, iteration: Iteration, points: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], str]:
    from evaluation.e3s_judge import plan_scores

    rows, judge = [], ""
    for run, judgement in _runs(scenario, iteration):
        mode, attempt = run.rsplit("-", 1)
        judge = judge or judgement.get("penilai", "")
        rows.append(
            {"run": run, "mode": mode, "attempt": int(attempt), **plan_scores(points, judgement)}
        )
    return rows, judge


def plan_quality(folder: Path) -> PlanQuality:
    key = _json(folder / "kunci.json")
    titles = {s["id"]: s["judul"] for s in key["skenario"]}
    changed = {s["id"]: s["perubahan"] for s in key["skenario"]}
    stack_at = _stack_at(key)
    root = folder / "e3s"
    scenarios = (
        sorted(p for p in root.iterdir() if _SCENARIO_ID.match(p.name)) if root.is_dir() else []
    )
    iterations = []
    for iteration in ITERATIONS:
        every: list[dict[str, Any]] = []
        all_points: list[dict[str, Any]] = []
        judges: list[str] = []
        per_scenario = []
        for scenario in scenarios:
            points = _key_points(scenario)
            rows, judge = _scenario_runs(scenario, iteration, points)  # type: ignore[arg-type]
            if not rows:
                continue
            judges.append(judge)
            every += rows
            all_points += points
            gateways = [c["gateway"] for c in changed.get(scenario.name, [])]
            per_scenario.append(
                ScenarioQuality(
                    id=scenario.name,
                    title=titles.get(scenario.name, scenario.name),
                    stack=next((stack_at[g] for g in gateways if g in stack_at), None),
                    task=_task(scenario),
                    points=len(points),
                    stack_points=sum(1 for p in points if p.get("stack")),
                    core_points=sum(1 for p in points if p["jenis"] == "inti"),
                    metrics=_metrics(rows),
                    runs=[
                        RunScore(**{k: v for k, v in r.items() if k != "recall_layer"})
                        for r in rows
                    ],
                )
            )
        if not every:
            continue
        iterations.append(
            IterationQuality(
                id=iteration,
                judge=next((j for j in judges if j), ""),
                plans_per_mode={
                    m: sum(1 for r in every if r["mode"] == m)
                    for m in MODES
                    if any(r["mode"] == m for r in every)
                },
                metrics=_metrics(every),
                layers=_layers(every, all_points),
                scenarios=per_scenario,
            )
        )
    return PlanQuality(iterations=iterations)


def _layers(rows: list[dict[str, Any]], points: list[dict[str, Any]]) -> list[LayerCompare]:
    out = []
    for layer in LAYERS:
        full, generic, _ = _compare(rows, lambda r, name=layer: r["recall_layer"][name])
        count = sum(1 for p in points if p["layer"] == layer)
        out.append(LayerCompare(layer=layer, points=count, full=full, generic=generic))
    return out


# --- one run ------------------------------------------------------------------------------------


def load_run(folder: Path, iteration: str, scenario: str, run: str) -> RunDetail:
    if iteration not in ITERATIONS or not _SCENARIO_ID.match(scenario) or not _RUN_ID.match(run):
        raise InvalidInput("Unknown iteration, scenario or run.", code="STACK_EVAL_RUN_INVALID")
    base = folder / "e3s" / scenario
    plans = "plans" if iteration == "v2" else "plans/v1"
    judgement_path = base / ITERATIONS[iteration] / f"{run}.json"
    plan_path = base / plans / f"{run}.json"
    if not judgement_path.is_file() or not plan_path.is_file():
        raise NotFound(
            f"No judged plan {iteration}/{scenario}/{run}.", code="STACK_EVAL_RUN_MISSING"
        )
    judgement, plan = _json(judgement_path), _json(plan_path)
    verdicts = {p["id"]: p for p in judgement["points"]}
    steps = {s["id"]: s for s in judgement["steps"]}
    return RunDetail(
        iteration=iteration,
        scenario=scenario,
        run=run,
        judge=judgement.get("penilai", ""),
        points=[
            RunPoint(
                id=p["id"],
                layer=p["layer"],
                kind=p["jenis"],
                stack=bool(p.get("stack")),
                text=p["poin"],
                evidence=p.get("bukti", ""),
                score=float(verdicts.get(p["id"], {}).get("score", 0)),
                steps=verdicts.get(p["id"], {}).get("steps", []),
                reason=verdicts.get(p["id"], {}).get("reason", ""),
            )
            for p in _key_points(base)
        ],
        steps=[
            RunStep(
                id=s["id"],
                layer=s.get("layer", ""),
                title=s.get("title", ""),
                verdict=steps.get(s["id"], {}).get("verdict", ""),
                points=steps.get(s["id"], {}).get("points", []),
                reason=steps.get(s["id"], {}).get("reason", ""),
            )
            for s in plan["steps"]
        ],
    )


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise StackEvalMissing(f"{path.name} is missing.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise StackEvalInvalid(f"{path.name} could not be read: {exc}") from exc
