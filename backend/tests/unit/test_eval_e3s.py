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


def test_a_point_counts_only_through_a_step_that_is_not_wrong() -> None:
    steps = [{"id": "S1", "verdict": "sesuai"}, {"id": "S2", "verdict": "keliru"}]
    judgement = {
        "points": [
            {"id": "K1", "score": "1", "steps": ["S1"]},
            {"id": "K2", "score": "0.5", "steps": ["S2"]},  # only a wrong step: not covered
            {"id": "K3", "score": "1", "steps": []},  # no step at all: not covered
            {"id": "K4", "score": "1", "steps": ["S2", "S1"]},
        ],
        "steps": steps,
    }

    s = plan_scores(POINTS, judgement)

    assert s["recall"] == pytest.approx(2 / 4)
    assert s["inconsistent"] == 2


def test_modes_are_compared_with_mann_whitney_and_cliffs_delta() -> None:
    from evaluation.e3s_judge import compare_modes

    full = [{"recall": v} for v in (0.6, 0.7, 0.8, 0.9)]
    ablation = [{"recall": v} for v in (0.1, 0.2, 0.3, 0.4)]

    result = compare_modes(full, ablation, ("recall",))["recall"]

    assert result["cliffs_delta"] == 1.0  # every full plan above every ablation plan
    assert result["p"] == pytest.approx(0.0286, abs=1e-4)  # exact two-sided, n = 4 and 4
    assert (result["n_full"], result["n_ablation"]) == (4, 4)


def test_cohens_kappa_matches_the_textbook_values() -> None:
    from evaluation.e3s_judge import cohens_kappa

    same = ["1", "0", "0.5", "1"]
    assert cohens_kappa(same, same, ("0", "0.5", "1")) == 1.0
    # 2x2 example: 20 yes-yes, 5 yes-no, 10 no-yes, 15 no-no -> po 0.7, pe 0.5, kappa 0.4
    a = ["y"] * 25 + ["n"] * 25
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    assert cohens_kappa(a, b, ("y", "n")) == pytest.approx(0.4)
    # quadratic weights: a one-step disagreement on an ordered scale costs a quarter of two steps
    weighted = cohens_kappa(["0", "1"], ["0.5", "1"], ("0", "0.5", "1"), weighted=True)
    assert weighted == pytest.approx(1 - 0.125 / 0.375)  # observed and expected disagreement


def test_agreement_between_two_judgements_of_the_same_plans() -> None:
    from evaluation.e3s_judge import agreement_of

    first = JUDGEMENT
    second = {
        "points": [{**p, "score": "1"} if p["id"] == "K2" else p for p in JUDGEMENT["points"]],
        "steps": JUDGEMENT["steps"],
    }

    result = agreement_of([(first, second)])

    assert result["points"] == 4 and result["steps"] == 4
    assert result["point_exact"] == pytest.approx(3 / 4)
    assert result["step_exact"] == 1.0
    assert result["step_kappa"] == 1.0


def test_a_later_iteration_keeps_its_plans_and_judgements_in_its_own_folders() -> None:
    from evaluation.e3s import ROOT, plan_path
    from evaluation.e3s_judge import FIRST, judgement_path

    plan = plan_path("12-e3s-kalender-tim", "full", 2, iteration="v3")

    assert plan == ROOT / "12-e3s-kalender-tim" / "plans" / "v3" / "full-2.json"
    assert judgement_path("12-e3s-kalender-tim", plan, FIRST, iteration="v3") == (
        ROOT / "12-e3s-kalender-tim" / "penilaian" / "v3" / "full-2.json"
    )
    # The current iteration stays where it was.
    assert plan_path("12-e3s-kalender-tim", "full", 2) == (
        ROOT / "12-e3s-kalender-tim" / "plans" / "full-2.json"
    )


def test_scores_of_an_iteration_that_has_no_judgements_yet_are_empty() -> None:
    from evaluation.e3s_judge import score

    assert score(iteration="v-none")["plans"] == []


def test_held_out_scenarios_read_their_draft_from_their_own_folder() -> None:
    from evaluation.e3s import ALL, HELD_OUT, HELD_OUT_BY_ITERATION, ROOT, SCENARIOS, _draft

    assert HELD_OUT_BY_ITERATION == {
        "v3": ("15-e3s-serah-terima", "16-e3s-pengganti-atau-catatan"),
        "v4": ("17-e3s-cuti-mendadak", "18-e3s-tindak-lanjut-keputusan"),
        "v5": ("19-e3s-persiapan-berangkat", "20-e3s-tindak-penolakan"),
    }
    assert HELD_OUT_BY_ITERATION["v5"] == HELD_OUT
    assert [s[:2] for s in ALL] == [str(n) for n in range(12, 24)]
    for scenario in ALL[len(SCENARIOS) :]:
        own = (ROOT / scenario / "l2-permintaan-cuti.bpmn").read_text(encoding="utf-8")
        assert _draft(scenario) == own


def test_held_out_scenarios_have_a_task_text_and_a_key_the_judge_can_read() -> None:
    from evaluation.e3s import HELD_OUT, HELD_OUT_V3, HELD_OUT_V4
    from evaluation.e3s_judge import _key_points, _task

    for scenario in HELD_OUT_V3 + HELD_OUT_V4 + HELD_OUT:
        points = _key_points(scenario)
        assert points and all(not p["id"].startswith("S") for p in points)
    assert "Isi rencana serah terima" in _task(HELD_OUT_V3[0])
    assert "Tunjuk pengganti tugas" in _task(HELD_OUT_V3[1])
    assert "Tunjuk rekan cadangan" in _task(HELD_OUT_V4[0])
    assert "Usulkan tanggal lain" in _task(HELD_OUT_V4[1])
    assert "Alihkan surel kantor" in _task(HELD_OUT[0])
    assert "Jadwalkan pembicaraan" in _task(HELD_OUT[1])


def test_the_development_scenarios_still_read_their_draft_from_the_stack_key() -> None:
    from evaluation.e3s import ROOT, _draft

    assert "GW-LV-SETUJU-SPLIT" in _draft("12-e3s-kalender-tim")
    assert not (ROOT / "12-e3s-kalender-tim" / "l2-permintaan-cuti.bpmn").exists()


def test_a_plan_made_from_another_scenarios_draft_is_refused() -> None:
    import hashlib

    import pytest

    from evaluation.e3s import HELD_OUT, DraftMismatch, _draft, check_draft

    own = hashlib.sha256(_draft(HELD_OUT[0]).encode()).hexdigest()
    other = hashlib.sha256(_draft(HELD_OUT[1]).encode()).hexdigest()
    check_draft(HELD_OUT[0], own)
    with pytest.raises(DraftMismatch, match=HELD_OUT[0]):
        check_draft(HELD_OUT[0], other)
