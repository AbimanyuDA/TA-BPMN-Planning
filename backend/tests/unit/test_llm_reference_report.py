import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.api.v1.plans import get_plan_service
from app.api.v1.projects import get_project_service
from app.core.config import REPO_ROOT
from app.core.errors import InvalidInput, NotFound
from app.main import create_app
from app.projects.models import Project
from app.projects.service import ProjectService
from app.reports.llm_reference import (
    ReportInvalid,
    ReportMissing,
    list_reports,
    load_report,
    project_slug,
    report_for_project,
)
from tests.fakes import FakeGraphStore, local_client, make_settings
from tests.memory_repos import InMemoryProjectRepository


def point(pid: str, layer: str = "db", kind: str = "inti") -> dict[str, str]:
    return {"id": pid, "layer": layer, "jenis": kind, "poin": f"poin {pid}", "bukti": "x.go"}


KEY: dict[str, Any] = {
    "implementor": "Claude",
    "aturan_poin": "satu poin satu perubahan",
    "skenario": [
        {
            "id": "A",
            "proses": "Proses A",
            "commit": "skenario-a",
            "poin": [
                point("A1"),
                point("A2", "test"),
                point("A3", "ui", "pendukung"),
                point("A4", "test"),
            ],
        },
        {"id": "B", "proses": "Proses B", "commit": "skenario-b", "poin": [point("B1", "api")]},
    ],
}

PLANS = {
    "A": {"id": "plan-a", "versi": 3, "langkah": 3},
    "B": {"id": "plan-b", "versi": 1, "langkah": 1},
}

MATCH: dict[str, Any] = {
    "penilai": "Claude",
    "plan": PLANS,
    "temuan": [{"judul": "Judul", "isi": "Isi"}],
    "ancaman_validitas": ["Satu model"],
    "cakupan": [
        {"poin": "A1", "nilai": 1, "langkah": ["S1"], "catatan": "ok"},
        {"poin": "A2", "nilai": 0.5, "langkah": ["S2"], "catatan": "separuh"},
        {"poin": "A3", "nilai": 1, "langkah": ["S3"], "catatan": "ok"},
        {"poin": "A4", "nilai": 0, "langkah": [], "catatan": "tidak ada"},
        {"poin": "B1", "nilai": 1, "langkah": ["S1"], "catatan": "ok"},
    ],
    "ketepatan": [
        {"plan": "A", "langkah": "S1", "kelas": "sesuai", "poin": ["A1"]},
        {"plan": "A", "langkah": "S2", "kelas": "wajar", "poin": []},
        {"plan": "A", "langkah": "S3", "kelas": "tidak_perlu", "poin": ["A3"], "catatan": "dup"},
        {"plan": "B", "langkah": "S1", "kelas": "sesuai", "poin": ["B1"]},
    ],
}

ABOUT = {"judul": "Fitur uji", "deskripsi": "Deskripsi", "tanggal": "2026-11-30"}


def write(
    folder: Path,
    key: dict[str, Any] = KEY,
    match: dict[str, Any] = MATCH,
    about: dict[str, Any] | None = ABOUT,
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kunci.json").write_text(json.dumps(key))
    (folder / "pencocokan.json").write_text(json.dumps(match))
    if about is not None:
        (folder / "laporan.json").write_text(json.dumps(about))
    return folder


def test_recall_counts_half_points_only_when_lenient(tmp_path: Path) -> None:
    report = load_report(write(tmp_path / "fitur"))

    a = report.scenarios[0].scores
    assert (a.points, a.covered, a.partial, a.missed) == (4, 2, 1, 1)
    assert a.recall_lenient == 62.5  # (1 + 0.5 + 1 + 0) / 4
    assert a.recall_strict == 50.0
    assert report.scenarios[0].core.recall_lenient == 50.0  # A1, A2, A4
    assert report.scores.recall_lenient == 70.0  # 3.5 / 5


def test_precision_and_f1_come_from_exact_ratios(tmp_path: Path) -> None:
    report = load_report(write(tmp_path / "fitur"))

    total = report.scores
    assert (total.steps, total.correct_steps, total.false_positives) == (4, 3, 1)
    assert total.precision == 75.0
    assert total.f1_lenient == 72.4  # 2 * 0.75 * 0.7 / 1.45
    assert total.f1_strict == 66.7  # 2 * 0.75 * 0.6 / 1.35
    assert report.scenarios[0].steps[2].note == "dup"


def test_recall_per_layer_follows_the_planner_order(tmp_path: Path) -> None:
    report = load_report(write(tmp_path / "fitur"))

    layers = {r.layer: r for r in report.layers}
    assert [r.layer for r in report.layers] == ["db", "api", "ui", "test"]
    assert layers["test"].recall_lenient == 25.0  # A2 half, A4 missed
    assert layers["test"].recall_strict == 0.0


def test_points_and_details_are_carried(tmp_path: Path) -> None:
    report = load_report(write(tmp_path / "fitur"))

    a2 = report.scenarios[0].points[1]
    assert (a2.id, a2.score, a2.plan_steps, a2.note) == ("A2", 0.5, ["S2"], "separuh")
    assert (report.id, report.title, report.date) == ("fitur", "Fitur uji", "2026-11-30")
    assert report.scenarios[0].plan.id == "plan-a"
    assert report.findings[0].title == "Judul"
    assert report.threats == ["Satu model"]


def test_title_falls_back_to_the_folder_name(tmp_path: Path) -> None:
    assert load_report(write(tmp_path / "tanpa-laporan", about=None)).title == "tanpa-laporan"


def test_a_point_without_a_match_is_reported(tmp_path: Path) -> None:
    incomplete = {**MATCH, "cakupan": MATCH["cakupan"][:-1]}

    with pytest.raises(ReportInvalid, match="B1"):
        load_report(write(tmp_path / "fitur", match=incomplete))


def test_a_score_other_than_0_half_or_1_is_refused(tmp_path: Path) -> None:
    odd = {**MATCH, "cakupan": [{**MATCH["cakupan"][0], "nilai": 0.7}, *MATCH["cakupan"][1:]]}

    with pytest.raises(ReportInvalid):
        load_report(write(tmp_path / "fitur", match=odd))


def test_project_slug_is_the_folder_name_in_lower_case() -> None:
    assert project_slug("/Users/abi/Project/Simple-Cuti") == "simple-cuti"
    assert project_slug("/Users/abi/Project/Simple ERP/") == "simple-erp"


def test_reports_are_listed_per_project_and_a_broken_one_says_why(tmp_path: Path) -> None:
    evaluations = tmp_path / "simple-cuti" / "e3-referensi-llm"
    write(evaluations / "fitur-a")
    write(evaluations / "fitur-b", match={**MATCH, "cakupan": []})
    (evaluations / "catatan").mkdir()  # no kunci.json: not an evaluation

    items = list_reports(tmp_path, "/Users/abi/Project/Simple-Cuti")

    assert [i.id for i in items] == ["fitur-a", "fitur-b"]
    assert items[0].scores is not None and items[0].scores.f1_lenient == 72.4
    assert items[1].scores is None and items[1].problem
    assert list_reports(tmp_path, "/Users/abi/Project/Simple-ERP") == []


def test_a_report_name_cannot_leave_the_project_folder(tmp_path: Path) -> None:
    with pytest.raises(InvalidInput):
        report_for_project(tmp_path, "/x/Simple-Cuti", "../../etc")
    with pytest.raises(ReportMissing):
        report_for_project(tmp_path, "/x/Simple-Cuti", "belum-ada")


def test_the_evaluation_in_the_repository_is_complete() -> None:
    items = list_reports(REPO_ROOT / "eval" / "ground_truth", "/anywhere/Simple-Cuti")

    report = next(i for i in items if i.id == "kelola-jatah-cuti")
    assert report.problem is None
    assert report.scores is not None
    assert (report.scores.points, report.scores.steps) == (33, 24)


def project_app(eval_root: Path) -> Any:
    repo = InMemoryProjectRepository()
    now = datetime(2026, 11, 30, tzinfo=UTC)
    project = Project(
        id="p1",
        name="Simple Cuti",
        root_path="/Users/abi/Project/Simple-Cuti",
        layer_rules=[],
        created_at=now,
        updated_at=now,
    )
    asyncio.run(repo.add(project))
    app = create_app(settings=make_settings(eval_root=eval_root), graph=FakeGraphStore())
    app.dependency_overrides[get_project_service] = lambda: ProjectService(repo)
    return app


def test_endpoints_list_and_serve_a_project_evaluation(tmp_path: Path) -> None:
    write(tmp_path / "simple-cuti" / "e3-referensi-llm" / "fitur")
    with local_client(project_app(tmp_path)) as api:
        listed = api.get("/api/v1/projects/p1/eval-reports")
        one = api.get("/api/v1/projects/p1/eval-reports/fitur")

    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["title"] == "Fitur uji"
    assert one.status_code == 200, one.text
    assert one.json()["scores"]["f1_lenient"] == 72.4
    assert one.json()["layers"][0]["layer"] == "db"


def test_endpoint_errors(tmp_path: Path) -> None:
    with local_client(project_app(tmp_path)) as api:
        missing = api.get("/api/v1/projects/p1/eval-reports/belum-ada")
        no_project = api.get("/api/v1/projects/nope/eval-reports")
        empty = api.get("/api/v1/projects/p1/eval-reports")

    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "EVAL_REPORT_MISSING"
    assert no_project.status_code == 404
    assert empty.json() == {"items": []}


class FakePlans:
    """Stands in for the plan service: which process each stored plan belongs to."""

    def __init__(self, owners: dict[str, str]) -> None:
        self.owners = owners

    async def get(self, plan_id: str) -> Any:
        if plan_id not in self.owners:
            raise NotFound(f"Plan {plan_id} does not exist.", code="PLAN_NOT_FOUND")
        return type("P", (), {"id": plan_id, "process_id": self.owners[plan_id]})()


def test_references_say_which_plan_version_of_which_process_was_evaluated(tmp_path: Path) -> None:
    write(tmp_path / "simple-cuti" / "e3-referensi-llm" / "fitur")
    app = project_app(tmp_path)
    # plan-b was deleted since: its process is unknown, the reference stays.
    app.dependency_overrides[get_plan_service] = lambda: FakePlans({"plan-a": "proc-a"})
    with local_client(app) as api:
        response = api.get("/api/v1/projects/p1/eval-references")

    assert response.status_code == 200, response.text
    items = {i["scenario_id"]: i for i in response.json()["items"]}
    assert items["A"]["plan_id"] == "plan-a"
    assert items["A"]["plan_version"] == 3
    assert items["A"]["process_id"] == "proc-a"
    assert items["A"]["report_title"] == "Fitur uji"
    assert items["A"]["scores"]["f1_lenient"] == report_a_f1(tmp_path)
    assert items["B"]["process_id"] is None


def test_a_project_without_evaluations_has_no_references(tmp_path: Path) -> None:
    app = project_app(tmp_path)
    app.dependency_overrides[get_plan_service] = lambda: FakePlans({})
    with local_client(app) as api:
        assert api.get("/api/v1/projects/p1/eval-references").json() == {"items": []}


def report_a_f1(root: Path) -> float:
    return (
        load_report(root / "simple-cuti" / "e3-referensi-llm" / "fitur")
        .scenarios[0]
        .scores.f1_lenient
    )
