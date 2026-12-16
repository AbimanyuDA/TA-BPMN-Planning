import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.core.config import REPO_ROOT
from app.reports.graph_compare import detection, load_graph_comparison, plans_with_and_without
from tests.fakes import local_client
from tests.unit.test_stack_eval_report import EVAL_ROOT, _judgement, _point, _write, project_app

CASE = EVAL_ROOT / "simple-cuti" / "studi-kasus-stack"
RESULTS = REPO_ROOT / "eval" / "results"


def small_case(root: Path) -> Path:
    """Two scenarios judged in v3; only the first has plans made without the graph."""
    for scenario, modes in {
        "12-e3s-uji": ("full", "generic", "text", "elements"),
        "13-e3s-lain": ("full", "generic"),
    }.items():
        folder = root / "e3s" / scenario
        points = [_point("P1", "db", False), _point("P2", "state", True)]
        _write(folder / "kunci.json", {"skenario": [{"id": "K", "poin": points}]})
        (folder / "01-tugas.md").write_text(
            "# Tugas untuk implementor: kalender tim (XOR-AND)\n\n---\n\nTeks.", encoding="utf-8"
        )
        for mode in modes:
            stack = "1" if mode == "full" else "0"
            for n in (1, 2):
                _write(
                    folder / "penilaian" / "v3" / f"{mode}-{n}.json",
                    _judgement(["1", stack], ["sesuai"]),
                )
    return root


def test_only_scenarios_planned_both_ways_are_compared(tmp_path: Path) -> None:
    (v3,) = plans_with_and_without(small_case(tmp_path))

    assert (v3.iteration, v3.judge) == ("v3", "judge-model")
    assert [s.id for s in v3.scenarios] == ["12-e3s-uji"]
    assert v3.scenarios[0].title == "Kalender tim (XOR-AND)"
    assert v3.plans_per_mode == {"full": 2, "generic": 2, "text": 2, "elements": 2}
    stack = next(m for m in v3.metrics if m.metric == "recall_stack")
    assert {mode: s.mean for mode, s in stack.modes.items()} == {
        "full": 1.0,
        "generic": 0.0,
        "text": 0.0,
        "elements": 0.0,
    }
    assert set(stack.p) == {"generic", "text", "elements"}


def test_held_out_scenarios_are_never_pooled_with_the_ones_the_rules_were_revised_on(
    tmp_path: Path,
) -> None:
    for scenario, level in {"12-e3s-kalender-tim": "1", "19-e3s-persiapan-berangkat": "0"}.items():
        folder = tmp_path / "e3s" / scenario
        points = [_point("P1", "db", False), _point("P2", "state", True)]
        _write(folder / "kunci.json", {"skenario": [{"id": "K", "poin": points}]})
        for mode in ("full", "generic", "text", "elements"):
            judged = _judgement(["1", level], ["sesuai"])
            _write(folder / "penilaian" / "v5" / f"{mode}-1.json", judged)

    held_out, development = plans_with_and_without(tmp_path)

    assert (held_out.iteration, held_out.part) == ("v5", "held_out")
    assert [s.id for s in held_out.scenarios] == ["19-e3s-persiapan-berangkat"]
    assert (development.iteration, development.part) == ("v5", "development")
    assert [s.id for s in development.scenarios] == ["12-e3s-kalender-tim"]
    recall = [g.metrics[0].modes["full"].mean for g in (held_out, development)]
    assert recall[0] != recall[1]


def test_the_cost_of_a_plan_comes_from_the_judged_plans(tmp_path: Path) -> None:
    folder = small_case(tmp_path) / "e3s" / "12-e3s-uji" / "plans" / "v3"
    run = {"input_tokens": 80_000, "output_tokens": 10_000, "latency_ms": 100_000}
    _write(folder / "full-1.json", {"run": run})
    _write(folder / "full-2.json", {"run": {**run, "input_tokens": 100_000, "latency_ms": 60_000}})
    _write(folder / "text-1.json", {"tokens": 50_000, "seconds": 20.5})
    _write(folder / "text-9.json", {"tokens": 1, "seconds": 1})  # never judged

    (v3,) = plans_with_and_without(tmp_path)

    assert v3.cost["full"].model_dump() == {"tokens": 100_000, "seconds": 80.0}
    assert v3.cost["text"].model_dump() == {"tokens": 50_000, "seconds": 20.5}
    assert "elements" not in v3.cost


def test_no_judged_plans_gives_no_comparison(tmp_path: Path) -> None:
    assert plans_with_and_without(tmp_path) == []


def test_only_the_labelled_graph_states_the_stack_changes() -> None:
    result = detection(CASE)

    rows = {r.name: r for r in result.representations}
    assert (result.scenarios, result.changes) == (15, 16)
    assert [r.graph for r in result.representations] == [False, False, True, True]
    assert {name: r.score.tp for name, r in rows.items()} == {
        "text": 0,
        "elements": 0,
        "graph_generic": 0,
        "graph_tau": 16,
    }
    assert rows["text"].items_new_ids > rows["text"].items > rows["graph_tau"].items


@pytest.mark.parametrize(
    ("iteration", "part", "file"),
    [
        ("v3", "all", "e3s-tanpa-graf-v3-20261208-115236.json"),
        ("v4", "held_out", "e3s-uji-v4-20261208-200955.json"),
        ("v5", "held_out", "e3s-uji-v5-20261210-193052.json"),
        ("v5", "development", "e3s-pengembangan-v5-20261210-175735.json"),
        ("v5", "extra", "e3s-uji-tambahan-v5-20261214-075926.json"),
    ],
)
def test_the_page_shows_the_numbers_of_the_written_results(
    iteration: str, part: str, file: str
) -> None:
    written: dict[str, Any] = json.loads((RESULTS / file).read_text(encoding="utf-8"))
    groups = load_graph_comparison(CASE).plans
    group = next(g for g in groups if (g.iteration, g.part) == (iteration, part))

    for metric in group.metrics:
        for mode, stat in metric.modes.items():
            values = [p[metric.metric] for p in written["plans"] if p["mode"] == mode]
            present = [v for v in values if v is not None]
            assert stat.n == len(present)
            assert stat.mean == pytest.approx(sum(present) / len(present), abs=1e-4)
        for mode, p in metric.p.items():
            expected = written["tests_against_full"][mode][metric.metric]["p"]
            if math.isnan(expected):  # every plan tied, so there is no p; the API sends null
                assert p is None
            else:
                assert p == pytest.approx(expected, abs=1e-5)


def test_held_out_scenarios_are_marked_per_iteration() -> None:
    groups = load_graph_comparison(CASE).plans
    marked = {(g.iteration, g.part): [s.id[:2] for s in g.scenarios if s.held_out] for g in groups}

    assert marked[("v3", "all")] == ["15", "16"]
    assert marked[("v4", "held_out")] == ["17", "18"]
    assert marked[("v5", "held_out")] == ["19", "20"]
    assert all(not ids for (_, part), ids in marked.items() if part == "development")


def test_endpoint(tmp_path: Path) -> None:
    with local_client(project_app(EVAL_ROOT, "/Users/abi/Project/Simple-Cuti-stack")) as api:
        found = api.get("/api/v1/projects/p1/graph-comparison")
    with local_client(project_app(tmp_path, "/Users/abi/Project/Simple-ERP")) as api:
        missing = api.get("/api/v1/projects/p1/graph-comparison")

    assert found.status_code == 200, found.text
    assert [g["iteration"] for g in found.json()["plans"]][:2] == ["v3", "v4"]
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "STACK_EVAL_MISSING"
