"""E3-S scoring and what the judge is shown."""

import pytest

from evaluation.e3s_judge import messages, plan_scores

POINTS = [
    {"id": "K1", "layer": "db", "jenis": "inti", "stack": False, "poin": "Tabel"},
    {"id": "K2", "layer": "state", "jenis": "inti", "stack": True, "poin": "Sinkron"},
    {"id": "K3", "layer": "test", "jenis": "pendukung", "stack": True, "poin": "Tes"},
    {"id": "K4", "layer": "ui", "jenis": "inti", "stack": False, "poin": "Tampilan"},
]
JUDGEMENT = {
    "points": [
        {"id": "K1", "score": "1"},
        {"id": "K2", "score": "0.5"},
        {"id": "K3", "score": "0"},
        {"id": "K4", "score": "1"},
    ],
    "steps": [
        {"id": "S1", "verdict": "sesuai"},
        {"id": "S2", "verdict": "wajar"},
        {"id": "S3", "verdict": "tidak_perlu"},
        {"id": "S4", "verdict": "keliru"},
    ],
}


def test_plan_scores_follow_the_e3_rubric() -> None:
    s = plan_scores(POINTS, JUDGEMENT)

    assert s["recall"] == pytest.approx(2.5 / 4)
    assert s["recall_strict"] == pytest.approx(2 / 4)
    assert s["precision"] == pytest.approx(2 / 4)
    assert s["f1"] == pytest.approx(2 * 0.5 * 0.625 / (0.5 + 0.625))
    assert s["recall_stack"] == pytest.approx(0.5 / 2)
    assert s["recall_core"] == pytest.approx(2.5 / 3)
    assert s["recall_layer"]["state"] == 0.5 and s["recall_layer"]["api"] is None
    assert s["verdicts"] == {"sesuai": 1, "wajar": 1, "tidak_perlu": 1, "keliru": 1}


def test_a_point_the_judge_left_out_counts_as_missing() -> None:
    s = plan_scores(POINTS, {"points": JUDGEMENT["points"][:2], "steps": []})

    assert s["recall"] == pytest.approx(1.5 / 4)
    assert s["precision"] is None and s["f1"] is None


def test_the_judge_is_not_told_which_mode_made_the_plan() -> None:
    plan = {
        "steps": [
            {
                "id": "S1",
                "layer": "state",
                "action": "MODIFY",
                "target": {
                    "path": "backend/internal/leave/adapter/postgres/store.go",
                    "symbol": None,
                },
                "title": "Simpan persetujuan dan kalender bersama",
                "description": "Satu transaksi.",
                "acceptance_criteria": ["Keduanya tersimpan"],
            }
        ],
        "run": {"models": {"planner": "gemini"}},
    }
    text = "\n".join(m.content for m in messages("12-e3s-kalender-tim", plan)).lower()

    assert "s1 [state] modify backend/internal/leave/adapter/postgres/store.go" in text
    for leak in ("generic", "ablation", "full method", "τ ", "stack_handling", "gemini"):
        assert leak not in text
