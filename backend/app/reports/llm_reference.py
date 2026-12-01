"""E3 against implementations an LLM wrote, one folder per evaluation.

    eval/ground_truth/<project>/e3-referensi-llm/<evaluation>/
        laporan.json      title, description, date
        kunci.json        the answer key: change points read from the reference implementation
        pencocokan.json   how each point matched the planner's plan, and how each step was judged

<project> is the project folder's name in lower case ("Simple-Cuti" -> "simple-cuti"), so a project
finds its evaluations without storing anything in the database. The files stay in the planner's
repository, never in the project's: the planner indexes the project, and an answer key there would
be read by the agents it is meant to judge.

Scores are computed on every read, so editing a match shows at once. hitung.py next to the
evaluations computes the same numbers for the written report.
"""

import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, ValidationError

from app.core.errors import AppError, InvalidInput, NotFound

EVALUATIONS_DIR = "e3-referensi-llm"
CORRECT: frozenset[str] = frozenset({"sesuai", "wajar"})
LAYER_ORDER = ("db", "state", "usecase", "api", "ui", "style", "test")
_REPORT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


def _one_of_the_scores(value: float) -> float:
    if value not in (0, 0.5, 1):
        raise ValueError("a score is 0, 0.5 or 1")
    return value


# 1 covered, 0.5 partly covered, 0 missed.
Score = Annotated[float, AfterValidator(_one_of_the_scores)]
StepClass = Literal["sesuai", "wajar", "tidak_perlu", "keliru"]


class ReportMissing(NotFound):
    code = "EVAL_REPORT_MISSING"


class ReportInvalid(AppError):
    code = "EVAL_REPORT_INVALID"


# The files, as written by hand (field names follow the files, in Indonesian).


class _About(BaseModel):
    judul: str
    deskripsi: str = ""
    tanggal: str = ""
    repo_implementasi: str = ""


class _KeyPoint(BaseModel):
    id: str
    layer: str
    jenis: Literal["inti", "pendukung"]
    poin: str
    bukti: str


class _KeyScenario(BaseModel):
    id: str
    proses: str
    commit: str
    poin: list[_KeyPoint]


class _Key(BaseModel):
    implementor: str
    aturan_poin: str
    skenario: list[_KeyScenario]


class _Match(BaseModel):
    poin: str
    nilai: Score
    langkah: list[str]
    catatan: str


class _Step(BaseModel):
    plan: str
    langkah: str
    kelas: StepClass
    poin: list[str]
    catatan: str = ""


class _PlanRef(BaseModel):
    id: str
    versi: int
    langkah: int


class _Finding(BaseModel):
    judul: str
    isi: str


class _Matching(BaseModel):
    penilai: str
    plan: dict[str, _PlanRef]
    cakupan: list[_Match]
    ketepatan: list[_Step]
    temuan: list[_Finding] = Field(default_factory=list)
    ancaman_validitas: list[str] = Field(default_factory=list)


# What the API returns.


class Recall(BaseModel):
    """Recall over the answer key's points. Lenient counts a partly covered point as half."""

    points: int
    covered: int
    partial: int
    missed: int
    recall_lenient: float
    recall_strict: float


class Scores(Recall):
    """Recall over the key's points, precision over the plan's steps, and their F1."""

    steps: int
    correct_steps: int
    false_positives: int  # steps judged not needed or wrong
    precision: float
    f1_lenient: float
    f1_strict: float


class LayerRecall(Recall):
    layer: str


class PlanRef(BaseModel):
    id: str
    version: int
    steps: int


class PointResult(BaseModel):
    id: str
    layer: str
    kind: Literal["inti", "pendukung"]
    text: str
    evidence: str
    score: Score
    plan_steps: list[str]
    note: str


class StepResult(BaseModel):
    step: str
    judgement: StepClass
    points: list[str]
    note: str


class ScenarioResult(BaseModel):
    id: str
    process: str
    commit: str
    plan: PlanRef
    scores: Scores
    core: Recall
    points: list[PointResult]
    steps: list[StepResult]


class Finding(BaseModel):
    title: str
    body: str


class LlmReferenceReport(BaseModel):
    id: str
    title: str
    description: str
    date: str
    implementation_repo: str
    implementor: str
    judge: str
    point_rule: str
    scores: Scores
    core: Recall
    layers: list[LayerRecall]
    scenarios: list[ScenarioResult]
    findings: list[Finding]
    threats: list[str]


class ReportSummary(BaseModel):
    id: str
    title: str
    description: str
    date: str
    scores: Scores | None
    problem: str | None = None  # why the report cannot be read, when it cannot


def project_slug(root_path: str) -> str:
    """The folder name under eval/ground_truth for a project: "Simple-Cuti" -> "simple-cuti"."""
    name = Path(root_path.rstrip("/\\")).name
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def evaluations_dir(eval_root: Path, root_path: str) -> Path:
    return eval_root / project_slug(root_path) / EVALUATIONS_DIR


def list_reports(eval_root: Path, root_path: str) -> list[ReportSummary]:
    folder = evaluations_dir(eval_root, root_path)
    if not folder.is_dir():
        return []
    summaries = []
    for path in sorted(p for p in folder.iterdir() if (p / "kunci.json").is_file()):
        try:
            report = load_report(path)
        except AppError as exc:
            summaries.append(
                ReportSummary(
                    id=path.name,
                    title=path.name,
                    description="",
                    date="",
                    scores=None,
                    problem=exc.message,
                )
            )
            continue
        summaries.append(
            ReportSummary(
                id=report.id,
                title=report.title,
                description=report.description,
                date=report.date,
                scores=report.scores,
            )
        )
    return summaries


def report_for_project(eval_root: Path, root_path: str, report_id: str) -> LlmReferenceReport:
    if not _REPORT_ID.match(report_id):
        raise InvalidInput(
            f"'{report_id[:80]}' is not an evaluation name.", code="EVAL_REPORT_ID_INVALID"
        )
    return load_report(evaluations_dir(eval_root, root_path) / report_id)


def load_report(folder: Path) -> LlmReferenceReport:
    key = _read(folder, "kunci.json", _Key)
    matching = _read(folder, "pencocokan.json", _Matching)
    about = (
        _read(folder, "laporan.json", _About)
        if (folder / "laporan.json").is_file()
        else _About(judul=folder.name)
    )
    matches = {m.poin: m for m in matching.cakupan}
    unmatched = [p.id for s in key.skenario for p in s.poin if p.id not in matches]
    if unmatched:
        raise ReportInvalid(f"pencocokan.json has no score for {', '.join(unmatched)}.")
    no_plan = [s.id for s in key.skenario if s.id not in matching.plan]
    if no_plan:
        raise ReportInvalid(f"pencocokan.json names no plan for scenario {', '.join(no_plan)}.")

    scenarios = [_scenario(s, matches, matching) for s in key.skenario]
    every = [p for s in scenarios for p in s.points]
    layers = sorted({p.layer for p in every}, key=lambda name: (_layer_rank(name), name))
    return LlmReferenceReport(
        id=folder.name,
        title=about.judul,
        description=about.deskripsi,
        date=about.tanggal,
        implementation_repo=about.repo_implementasi,
        implementor=key.implementor,
        judge=matching.penilai,
        point_rule=key.aturan_poin,
        scores=_scores(every, [st for sc in scenarios for st in sc.steps]),
        core=_recall([p for p in every if p.kind == "inti"]),
        layers=[
            LayerRecall(layer=name, **_recall([p for p in every if p.layer == name]).model_dump())
            for name in layers
        ],
        scenarios=scenarios,
        findings=[Finding(title=f.judul, body=f.isi) for f in matching.temuan],
        threats=matching.ancaman_validitas,
    )


def _scenario(s: _KeyScenario, matches: dict[str, _Match], matching: _Matching) -> ScenarioResult:
    points = [
        PointResult(
            id=p.id,
            layer=p.layer,
            kind=p.jenis,
            text=p.poin,
            evidence=p.bukti,
            score=matches[p.id].nilai,
            plan_steps=matches[p.id].langkah,
            note=matches[p.id].catatan,
        )
        for p in s.poin
    ]
    steps = [
        StepResult(step=st.langkah, judgement=st.kelas, points=st.poin, note=st.catatan)
        for st in matching.ketepatan
        if st.plan == s.id
    ]
    plan = matching.plan[s.id]
    return ScenarioResult(
        id=s.id,
        process=s.proses,
        commit=s.commit,
        plan=PlanRef(id=plan.id, version=plan.versi, steps=plan.langkah),
        scores=_scores(points, steps),
        core=_recall([p for p in points if p.kind == "inti"]),
        points=points,
        steps=steps,
    )


def _ratios(points: list[PointResult]) -> tuple[float, float]:
    """Lenient and strict recall as ratios from 0 to 1."""
    if not points:
        return 0.0, 0.0
    lenient = sum(p.score for p in points) / len(points)
    strict = sum(1 for p in points if p.score == 1) / len(points)
    return lenient, strict


def _recall(points: list[PointResult]) -> Recall:
    lenient, strict = _ratios(points)
    return Recall(
        points=len(points),
        covered=sum(1 for p in points if p.score == 1),
        partial=sum(1 for p in points if p.score == 0.5),
        missed=sum(1 for p in points if p.score == 0),
        recall_lenient=_percent(lenient),
        recall_strict=_percent(strict),
    )


def _scores(points: list[PointResult], steps: list[StepResult]) -> Scores:
    lenient, strict = _ratios(points)
    correct = sum(1 for s in steps if s.judgement in CORRECT)
    precision = correct / len(steps) if steps else 0.0
    return Scores(
        **_recall(points).model_dump(),
        steps=len(steps),
        correct_steps=correct,
        false_positives=len(steps) - correct,
        precision=_percent(precision),
        f1_lenient=_percent(_f1(precision, lenient)),
        f1_strict=_percent(_f1(precision, strict)),
    )


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _percent(ratio: float) -> float:
    """Rounded once, from the exact ratio."""
    return round(100 * ratio, 1)


def _layer_rank(name: str) -> int:
    return LAYER_ORDER.index(name) if name in LAYER_ORDER else len(LAYER_ORDER)


def _read[T: BaseModel](folder: Path, name: str, model: type[T]) -> T:
    path = folder / name
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ReportMissing(f"No evaluation report at {path}.") from exc
    except OSError as exc:
        raise ReportInvalid(f"{path} could not be read: {exc.strerror}.") from exc
    try:
        return model.model_validate(json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ReportInvalid(f"{name} is not in the expected shape: {exc}") from exc


class EvalReference(BaseModel):
    """One evaluated plan: which evaluation, which scenario, which plan version it judged. A plan
    page shows it for that version, and says a newer version of the process is not evaluated."""

    report_id: str
    report_title: str
    scenario_id: str
    scenario_process: str
    plan_id: str
    plan_version: int
    process_id: str | None  # None when the evaluated plan is no longer stored
    scores: Scores


def load_reports(eval_root: Path, root_path: str) -> list[LlmReferenceReport]:
    """Every readable evaluation of a project; one that cannot be read is skipped here (the
    project page lists it with its problem)."""
    folder = evaluations_dir(eval_root, root_path)
    if not folder.is_dir():
        return []
    reports = []
    for path in sorted(p for p in folder.iterdir() if (p / "kunci.json").is_file()):
        try:
            reports.append(load_report(path))
        except AppError:
            continue
    return reports
