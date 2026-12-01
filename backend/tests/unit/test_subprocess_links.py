"""On a landscape (L0, L1), the order of and the choice between subprocesses is planned inside the
subprocesses; a change that only rewires call activities has nothing to ask about code."""

from tests.bpmn_builder import bpmn
from tests.unit.test_differ import diff_xml

TODAY = bpmn(
    [
        ("S", "startEvent", "Ada urusan cuti"),
        ("C1", "callActivity", "Pengajuan cuti", {"calledElement": "CUTI-L1"}),
        ("E", "endEvent", "Selesai"),
    ],
    [("S", "C1"), ("C1", "E")],
)


def _with_choice(second: tuple[str, ...]) -> bytes:
    return bpmn(
        [
            ("S", "startEvent", "Ada urusan cuti"),
            ("G1", "exclusiveGateway", "Urusan apa?"),
            ("C1", "callActivity", "Pengajuan cuti", {"calledElement": "CUTI-L1"}),
            second,  # type: ignore[list-item]
            ("G2", "exclusiveGateway", ""),
            ("E", "endEvent", "Selesai"),
        ],
        [
            ("S", "G1"),
            ("G1", "C1"),
            ("G1", "C2", 'urusan == "jatah"'),
            ("C1", "G2"),
            ("C2", "G2"),
            ("G2", "E"),
        ],
    )


def test_choosing_between_subprocesses_asks_nothing_about_code() -> None:
    redesign = _with_choice(
        ("C2", "callActivity", "Kelola jatah cuti", {"calledElement": "JATAH-L1"})
    )

    changes = diff_xml(TODAY, redesign).changes

    assert changes, "the choice is still reported"
    assert all(c.checklist == () for c in changes), [(c.type, c.checklist) for c in changes]


def test_a_branch_to_a_real_task_keeps_its_checklist() -> None:
    redesign = _with_choice(("C2", "userTask", "Set the allowance"))

    branch = next(c for c in diff_xml(TODAY, redesign).changes if c.type == "ADD_BRANCH")

    assert branch.checklist


def test_a_manual_task_is_work_outside_the_app() -> None:
    # BPMN: a manual task is done without any application, so it has no code.
    redesign = _with_choice(("C2", "manualTask", "Umumkan jatah ke karyawan"))

    changes = diff_xml(TODAY, redesign).changes

    assert all(c.checklist == () for c in changes), [(c.type, c.checklist) for c in changes]


def test_rewiring_only_events_asks_nothing() -> None:
    # A new process is planned against its start and end alone; that flow going away is no work.
    skeleton = bpmn([("S", "startEvent", "Start"), ("E", "endEvent", "End")], [("S", "E")])
    design = bpmn(
        [("S", "startEvent", "Start"), ("T", "userTask", "Fill in"), ("E", "endEvent", "End")],
        [("S", "T"), ("T", "E")],
    )

    changes = diff_xml(skeleton, design).changes

    removed = [c for c in changes if c.type == "SUCCESSOR_REMOVED"]
    assert removed and all(c.checklist == () for c in removed)
    assert any(c.checklist for c in changes if c.new_key == "T")


def test_a_lane_whose_actor_only_calls_subprocesses_asks_nothing() -> None:
    skeleton = bpmn([("S", "startEvent", "Start"), ("E", "endEvent", "End")], [("S", "E")])
    design = bpmn(
        [
            ("S", "startEvent", "Start"),
            ("C", "callActivity", "Tetapkan jatah", {"calledElement": "X-L3"}),
            ("M", "manualTask", "Umumkan jatah"),
            ("E", "endEvent", "End"),
        ],
        [("S", "C"), ("C", "M"), ("M", "E")],
        lanes={"HRD": ["S", "C", "M", "E"]},
    )

    changes = diff_xml(skeleton, design).changes

    assert [c for c in changes if c.type == "LANE_ADDED"]
    assert all(c.checklist == () for c in changes), [(c.type, c.checklist) for c in changes]


def test_a_lane_with_app_work_keeps_its_role_checklist() -> None:
    skeleton = bpmn([("S", "startEvent", "Start"), ("E", "endEvent", "End")], [("S", "E")])
    design = bpmn(
        [("S", "startEvent", "Start"), ("T", "userTask", "Isi jatah"), ("E", "endEvent", "End")],
        [("S", "T"), ("T", "E")],
        lanes={"HRD": ["S", "T", "E"]},
    )

    lane = next(c for c in diff_xml(skeleton, design).changes if c.type == "LANE_ADDED")

    assert lane.checklist
