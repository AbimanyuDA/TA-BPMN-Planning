"""E1-S and E2-S on the stack case study (eval/ground_truth/simple-cuti/studi-kasus-stack): the
full system against the ablation that treats every τ as a generic stack task."""

from evaluation import stacks


def test_e1s_full_handling_finds_every_task_with_its_kind_side_and_partner() -> None:
    result = stacks.run_e1s(stacks.load())
    full = result["summary"]["full"]

    assert full["tau"]["f1"] == full["label"]["f1"] == full["partner"]["f1"] == 1.0
    assert set(result["per_stack"]["full"]) == {"XOR-OR", "AND-OR", "XOR-AND"}


def test_e1s_generic_handling_finds_the_tasks_but_not_what_they_are() -> None:
    generic = stacks.run_e1s(stacks.load())["summary"]["generic"]

    assert generic["tau"]["recall"] == 1.0
    assert generic["label"]["recall"] == 0.0 and generic["partner"]["recall"] == 0.0


def test_e2s_scores_each_mode_against_the_key() -> None:
    result = stacks.run_e2s(stacks.load())

    assert result["summary"]["full"]["f1"] == 1.0
    assert result["summary"]["generic"]["recall"] == 0.0
    control = next(s for s in result["scenarios"] if s["id"].startswith("11-"))
    assert control["full"]["fp"] == 0
    # What the ablation reports instead of the structure: the tasks that moved in and out.
    added = next(s for s in result["scenarios"] if s["id"].startswith("05-"))
    assert "ACTIVITY_ADDED" in added["generic_reports"]
