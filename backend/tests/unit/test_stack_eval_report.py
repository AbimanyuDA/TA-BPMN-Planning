import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.api.v1.projects import get_project_service
from app.core.config import REPO_ROOT
from app.core.errors import InvalidInput, NotFound
from app.main import create_app
from app.projects.models import Project
from app.projects.service import ProjectService
from app.reports.stack_eval import (
    load_run,
    load_stack_report,
    plan_quality,
    stack_dir,
)
from tests.fakes import FakeGraphStore, local_client, make_settings
from tests.memory_repos import InMemoryProjectRepository

EVAL_ROOT = REPO_ROOT / "eval" / "ground_truth"
CASE = EVAL_ROOT / "simple-cuti" / "studi-kasus-stack"


# --- which project ------------------------------------------------------------------------------


def test_stack_dir_follows_the_project_folder(tmp_path: Path) -> None:
    (tmp_path / "simple-cuti" / "studi-kasus-stack").mkdir(parents=True)

    assert stack_dir(tmp_path, "/x/Simple-Cuti") == tmp_path / "simple-cuti" / "studi-kasus-stack"
    assert stack_dir(tmp_path, "/x/Simple-Cuti-stack/") == stack_dir(tmp_path, "/x/Simple-Cuti")
    assert stack_dir(tmp_path, "/x/Simple-ERP") is None


# --- E3-S on a small folder ---------------------------------------------------------------------


def _point(pid: str, layer: str, stack: bool) -> dict[str, Any]:
    return {"id": pid, "layer": layer, "jenis": "inti", "stack": stack, "poin": pid, "bukti": "x"}


def _judgement(scores: list[str], verdicts: list[str]) -> dict[str, Any]:
    return {
        "penilai": "judge-model",
        "plan": "x.json",
        "points": [
            {"id": f"P{i + 1}", "score": s, "steps": ["S1"], "reason": "r"}
            for i, s in enumerate(scores)
        ],
        "steps": [
            {"id": f"S{i + 1}", "verdict": v, "points": [], "reason": "r"}
            for i, v in enumerate(verdicts)
        ],
    }


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def small_case(root: Path) -> Path:
    """One E3-S scenario, two key points (one of them a stack point), two runs per mode."""
    _write(
        root / "kunci.json",
        {
            "proses": "P",
            "model": {},
            "skenario": [
                {
                    "id": "12-e3s-uji",
                    "judul": "Uji",
                    "baseline": "a.bpmn",
                    "draft": "b.bpmn",
                    "tau_draft": [
                        {
                            "dari": "G",
                            "ke": "S",
                            "jenis": "XOR-AND",
                            "sisi": "SPLIT",
                            "pasangan": None,
                        }
                    ],
                    "perubahan": [{"jenis": "STACK_FORMED", "gateway": "G"}],
                }
            ],
        },
    )
    scenario = root / "e3s" / "12-e3s-uji"
    _write(
        scenario / "kunci.json",
        {
            "skenario": [
                {"id": "K", "poin": [_point("P1", "db", False), _point("P2", "state", True)]}
            ]
        },
    )
    (scenario / "01-tugas.md").write_text("judul\n\n---\n\nTeks tugas.", encoding="utf-8")
    runs = {
        "full-1": (["1", "1"], ["sesuai", "wajar"]),
        "full-2": (["1", "0.5"], ["sesuai"]),
        "generic-1": (["1", "0"], ["sesuai", "keliru"]),
        "generic-2": (["0.5", "0"], ["sesuai"]),
    }
    for run, (scores, verdicts) in runs.items():
        _write(scenario / "penilaian" / f"{run}.json", _judgement(scores, verdicts))
        _write(
            scenario / "plans" / f"{run}.json",
            {
                "steps": [
                    {"id": f"S{i + 1}", "layer": "db", "title": f"Langkah {i + 1}"}
                    for i in range(len(verdicts))
                ]
            },
        )
    _write(scenario / "penilaian" / "v1" / "full-1.json", _judgement(["0", "0"], ["keliru"]))
    _write(
        scenario / "plans" / "v1" / "full-1.json",
        {"steps": [{"id": "S1", "layer": "db", "title": "Lama"}]},
    )
    return root


def test_plan_quality_aggregates_each_iteration(tmp_path: Path) -> None:
    quality = plan_quality(small_case(tmp_path))

    v2, v1 = quality.iterations
    assert (v2.id, v1.id) == ("v2", "v1")
    assert v2.judge == "judge-model"
    assert v2.plans_per_mode == {"full": 2, "generic": 2}
    stack = next(m for m in v2.metrics if m.metric == "recall_stack")
    assert (stack.full.mean, stack.generic.mean) == (0.75, 0.0)
    assert stack.p is not None
    scenario = v2.scenarios[0]
    assert (scenario.id, scenario.stack, scenario.points, scenario.stack_points) == (
        "12-e3s-uji",
        "XOR-AND",
        2,
        1,
    )
    assert scenario.task == "Teks tugas."
    assert [r.run for r in scenario.runs] == ["full-1", "full-2", "generic-1", "generic-2"]
    assert scenario.runs[2].precision == 0.5
    assert v1.plans_per_mode == {"full": 1}


def test_a_run_shows_points_and_steps_with_the_judges_reasons(tmp_path: Path) -> None:
    run = load_run(small_case(tmp_path), "v2", "12-e3s-uji", "generic-1")

    assert [(p.id, p.score, p.stack) for p in run.points] == [("P1", 1.0, False), ("P2", 0.0, True)]
    assert [(s.id, s.title, s.verdict) for s in run.steps] == [
        ("S1", "Langkah 1", "sesuai"),
        ("S2", "Langkah 2", "keliru"),
    ]
    assert load_run(tmp_path, "v1", "12-e3s-uji", "full-1").steps[0].title == "Lama"


@pytest.mark.parametrize(
    ("iteration", "scenario", "run"),
    [("v3", "12-e3s-uji", "full-1"), ("v2", "../x", "full-1"), ("v2", "12-e3s-uji", "full-x")],
)
def test_run_ids_are_checked_before_any_path(
    tmp_path: Path, iteration: str, scenario: str, run: str
) -> None:
    with pytest.raises(InvalidInput):
        load_run(small_case(tmp_path), iteration, scenario, run)


def test_a_missing_run_is_not_found(tmp_path: Path) -> None:
    with pytest.raises(NotFound):
        load_run(small_case(tmp_path), "v2", "12-e3s-uji", "full-9")


# --- the real case study ------------------------------------------------------------------------


def test_report_on_the_case_study() -> None:
    report = load_stack_report(CASE)

    assert report.case.process == "CUTI-L2-PERMINTAAN"
    assert len(report.case.scenarios) == 15
    assert report.case.taus_by_kind == {"XOR-OR": 2, "AND-OR": 4, "XOR-AND": 2}
    assert report.e1s.models == 16
    full = report.e1s.levels["full"]
    generic = report.e1s.levels["generic"]
    assert full["label"].recall == 1.0 and full["label"].tp == generic["tau"].tp
    assert generic["label"].recall == 0.0
    assert report.e2s.summary["full"].recall == 1.0
    assert report.e2s.summary["generic"].recall == 0.0
    control = next(s for s in report.e2s.scenarios if s.id == "11-ganti-nama-saja")
    assert (control.expected, control.full_found) == (0, 0)
    v2 = report.e3s.iterations[0]
    assert v2.plans_per_mode == {"full": 15, "generic": 15}
    stack = next(m for m in v2.metrics if m.metric == "recall_stack")
    assert stack.p is not None and stack.p < 0.001


# --- API ----------------------------------------------------------------------------------------


def project_app(eval_root: Path, root_path: str) -> Any:
    repo = InMemoryProjectRepository()
    now = datetime(2026, 12, 2, tzinfo=UTC)
    project = Project(
        id="p1",
        name="Simple Cuti (evaluasi stack)",
        root_path=root_path,
        layer_rules=[],
        created_at=now,
        updated_at=now,
    )
    asyncio.run(repo.add(project))
    app = create_app(settings=make_settings(eval_root=eval_root), graph=FakeGraphStore())
    app.dependency_overrides[get_project_service] = lambda: ProjectService(repo)
    return app


def test_endpoints_serve_the_report_and_one_run() -> None:
    with local_client(project_app(EVAL_ROOT, "/Users/abi/Project/Simple-Cuti-stack")) as api:
        report = api.get("/api/v1/projects/p1/stack-eval")
        run = api.get("/api/v1/projects/p1/stack-eval/runs/v2/12-e3s-kalender-tim/full-1")
        bad = api.get("/api/v1/projects/p1/stack-eval/runs/v2/12-e3s-kalender-tim/full-x")

    assert report.status_code == 200, report.text
    assert report.json()["e1s"]["models"] == 16
    assert run.status_code == 200, run.text
    assert run.json()["points"][0]["id"] == "K1"
    assert bad.status_code == 422


def test_a_project_without_the_case_study_gets_404(tmp_path: Path) -> None:
    with local_client(project_app(tmp_path, "/Users/abi/Project/Simple-ERP")) as api:
        response = api.get("/api/v1/projects/p1/stack-eval")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "STACK_EVAL_MISSING"
