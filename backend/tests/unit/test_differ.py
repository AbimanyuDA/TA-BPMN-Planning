from pathlib import Path

from app.bpmn.parser import parse_bpmn
from app.diff.changes import Change
from app.diff.differ import DiffResult, diff_processes
from app.diff.matcher import MatchSettings
from app.plans.context import top_level
from evaluation.bpmn_edit import BpmnEdit
from tests.bpmn_builder import bpmn
from tests.unit.test_matcher import FakeEmbedder, similar

P2P = (
    Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp" / "l2-procure-to-pay.bpmn"
).read_text()
SETTINGS = MatchSettings()


def diff_xml(
    old: str | bytes, new: str | bytes, embedder: FakeEmbedder | None = None, **kwargs: object
) -> DiffResult:
    old_process = parse_bpmn(old.encode() if isinstance(old, str) else old).processes[0]
    new_process = parse_bpmn(new.encode() if isinstance(new, str) else new).processes[0]
    return diff_processes(old_process, new_process, embedder or FakeEmbedder(), SETTINGS, **kwargs)  # type: ignore[arg-type]


def edited(*replacements: tuple[str, str]) -> str:
    text = P2P
    for old, new in replacements:
        assert old in text, old
        text = text.replace(old, new)
    return text


def of_type(result: DiffResult, change_type: str) -> list[Change]:
    return [c for c in result.changes if c.type == change_type]


def test_identical_versions_have_no_changes() -> None:
    assert diff_xml(P2P, P2P).changes == ()


def test_rename_keeps_identity_and_is_reported_once() -> None:
    result = diff_xml(
        P2P, edited(('name="Review purchase request"', 'name="Approve purchase request"'))
    )

    (change,) = result.changes
    assert change.type == "ACTIVITY_RENAMED"
    assert change.details == {
        "from": "Review purchase request",
        "to": "Approve purchase request",
        "activity_type": "userTask",
        "variant": "user",  # which checklist applied
    }
    assert change.summary == 'Renamed "Review purchase request" to "Approve purchase request".'


def test_moving_a_task_to_another_lane_is_an_actor_change() -> None:
    new = edited(
        ("<bpmn:flowNodeRef>PUR-PR-003</bpmn:flowNodeRef>", ""),
        (
            "<bpmn:flowNodeRef>PUR-PR-002</bpmn:flowNodeRef>",
            "<bpmn:flowNodeRef>PUR-PR-002</bpmn:flowNodeRef><bpmn:flowNodeRef>PUR-PR-003</bpmn:flowNodeRef>",
        ),
    )

    (change,) = diff_xml(P2P, new).changes
    assert change.type == "ACTOR_CHANGED"
    assert change.details == {
        "from": "Admin",
        "to": "Operator",
        "activity_type": "userTask",
        "variant": "user",
    }
    assert {item.layer for item in change.checklist} >= {"api", "ui", "test"}


def test_service_task_becoming_manual_work_uses_the_specific_checklist() -> None:
    new = edited(
        (
            '<bpmn:serviceTask id="PUR-PO-002" name="Issue purchase order">',
            '<bpmn:userTask id="PUR-PO-002" name="Issue purchase order">',
        ),
        (
            "<bpmn:outgoing>FLOW-P2P-008</bpmn:outgoing></bpmn:serviceTask>",
            "<bpmn:outgoing>FLOW-P2P-008</bpmn:outgoing></bpmn:userTask>",
        ),
    )

    (change,) = diff_xml(P2P, new).changes
    assert change.type == "TASK_TYPE_CHANGED"
    assert change.details["variant"] == "service_to_user"
    assert any(item.layer == "ui" for item in change.checklist)


def test_changed_guard_is_a_condition_change() -> None:
    new = edited(("decision = 'APPROVED'", "decision = 'APPROVED' and total &lt;= approvalLimit"))

    (change,) = diff_xml(P2P, new).changes
    assert change.type == "CONDITION_CHANGED"
    assert change.details["to"] == "decision = 'APPROVED' and total <= approvalLimit"


def test_inserting_a_manager_approval_is_one_insert_task_explaining_the_atomic_edits() -> None:
    new = edited(
        (
            'targetRef="PUR-PR-003" />',
            'targetRef="MGR-APPROVE" />'
            '<bpmn:sequenceFlow id="FLOW-MGR" sourceRef="MGR-APPROVE" targetRef="PUR-PR-003" />',
        ),
        (
            "</bpmn:laneSet>",
            '<bpmn:lane id="LANE-MGR" name="Manager">'
            "<bpmn:flowNodeRef>MGR-APPROVE</bpmn:flowNodeRef></bpmn:lane></bpmn:laneSet>",
        ),
        (
            '<bpmn:userTask id="PUR-PR-003"',
            '<bpmn:userTask id="MGR-APPROVE" name="Manager approval" />'
            '<bpmn:userTask id="PUR-PR-003"',
        ),
    )

    result = diff_xml(P2P, new)

    (insert,) = of_type(result, "INSERT_TASK")
    assert insert.new_key == "MGR-APPROVE"
    assert insert.details["after"] == "PUR-PR-002" and insert.details["before"] == "PUR-PR-003"
    assert insert.summary == (
        'Inserted "Manager approval" (Manager) between "Submit purchase request" and '
        '"Review purchase request".'
    )
    assert {c.type for c in result.changes if c.covered_by == insert.id} >= {
        "ACTIVITY_ADDED",
        "SUCCESSOR_ADDED",
        "SUCCESSOR_REMOVED",
    }
    assert of_type(result, "LANE_ADDED")[0].details == {"lane": "Manager"}
    assert {item.layer for item in insert.checklist} == {
        "ui",
        "style",
        "api",
        "usecase",
        "db",
        "state",
        "test",
    }
    assert all(c.checklist == () for c in result.changes if c.covered_by)


def test_removing_a_step_and_reconnecting_is_remove_with_rewire() -> None:
    new = edited(
        (
            '<bpmn:sequenceFlow id="FLOW-P2P-002" sourceRef="PUR-PR-001" targetRef="PUR-PR-002" />',
            "",
        ),
        (
            '<bpmn:sequenceFlow id="FLOW-P2P-003" sourceRef="PUR-PR-002" targetRef="PUR-PR-003" />',
            '<bpmn:sequenceFlow id="FLOW-P2P-003" sourceRef="PUR-PR-001" targetRef="PUR-PR-003" />',
        ),
        (
            '<bpmn:userTask id="PUR-PR-002" name="Submit purchase request">'
            "<bpmn:incoming>FLOW-P2P-002</bpmn:incoming>"
            "<bpmn:outgoing>FLOW-P2P-003</bpmn:outgoing></bpmn:userTask>",
            "",
        ),
    )

    result = diff_xml(P2P, new)

    (removal,) = of_type(result, "REMOVE_TASK_WITH_REWIRE")
    assert removal.old_key == "PUR-PR-002"
    assert (removal.details["after"], removal.details["before"]) == ("PUR-PR-001", "PUR-PR-003")


def test_new_decision_outcome_is_an_added_branch() -> None:
    new = edited(
        (
            '<bpmn:endEvent id="P2P-END-REJECTED"',
            '<bpmn:userTask id="PUR-PR-004" name="Revise purchase request" />'
            '<bpmn:endEvent id="P2P-END-REJECTED"',
        ),
        (
            '<bpmn:sequenceFlow id="FLOW-P2P-007"',
            '<bpmn:sequenceFlow id="FLOW-REV" name="Needs revision" '
            'sourceRef="GW-P2P-APPROVED" targetRef="PUR-PR-004" />'
            '<bpmn:sequenceFlow id="FLOW-P2P-007"',
        ),
    )

    result = diff_xml(P2P, new)

    (branch,) = of_type(result, "ADD_BRANCH")
    assert branch.old_key == "PUR-PR-003"
    assert branch.details["to"] == "PUR-PR-004"
    assert branch.details["type"] == "XOR"


SEQUENCE = bpmn(
    [
        ("A", "task", "Receive order"),
        ("B", "task", "Pick items"),
        ("C", "task", "Print label"),
        ("D", "task", "Ship"),
    ],
    [("A", "B"), ("B", "C"), ("C", "D")],
)


def test_running_two_steps_side_by_side_is_parallelize() -> None:
    parallel = bpmn(
        [
            ("A", "task", "Receive order"),
            ("p", "parallelGateway", ""),
            ("B", "task", "Pick items"),
            ("C", "task", "Print label"),
            ("q", "parallelGateway", ""),
            ("D", "task", "Ship"),
        ],
        [("A", "p"), ("p", "B"), ("p", "C"), ("B", "q"), ("C", "q"), ("q", "D")],
    )

    result = diff_xml(SEQUENCE, parallel)

    (change,) = of_type(result, "PARALLELIZE")
    assert change.old_key == "A"
    assert set(change.details["branches"]) == {"B", "C"}
    assert not of_type(diff_xml(parallel, SEQUENCE), "PARALLELIZE")
    assert of_type(diff_xml(parallel, SEQUENCE), "SERIALIZE")


def test_a_parallel_split_made_inclusive_is_a_type_change_not_serialize() -> None:
    # The branches of an OR split can still run side by side; what changes is which must run.
    parallel = bpmn(
        [
            ("A", "task", "Receive order"),
            ("p", "parallelGateway", ""),
            ("B", "task", "Pick items"),
            ("C", "task", "Print label"),
            ("q", "parallelGateway", ""),
            ("D", "task", "Ship"),
        ],
        [("A", "p"), ("p", "B"), ("p", "C"), ("B", "q"), ("C", "q"), ("q", "D")],
    )
    inclusive = parallel.replace(b"parallelGateway", b"inclusiveGateway")

    for old, new in ((parallel, inclusive), (inclusive, parallel)):
        result = diff_xml(old, new)
        assert not of_type(result, "SERIALIZE") and not of_type(result, "PARALLELIZE")
        assert [c for c in of_type(result, "RELATION_TYPE_CHANGED") if c.covered_by is None]


def test_swapping_two_steps_is_a_move() -> None:
    swapped = bpmn(
        [
            ("A", "task", "Receive order"),
            ("B", "task", "Pick items"),
            ("C", "task", "Print label"),
            ("D", "task", "Ship"),
        ],
        [("A", "C"), ("C", "B"), ("B", "D")],
    )

    moves = of_type(diff_xml(SEQUENCE, swapped), "MOVE_TASK")

    assert {m.old_key for m in moves} <= {"B", "C"} and moves


def test_ambiguous_replacement_is_flagged_for_a_person() -> None:
    new = edited(
        (
            'id="PUR-PR-003" name="Review purchase request"',
            'id="Activity_1x" name="Approve purchase request"',
        ),
        ('targetRef="PUR-PR-003"', 'targetRef="Activity_1x"'),
        ('sourceRef="PUR-PR-003"', 'sourceRef="Activity_1x"'),
        (
            "<bpmn:flowNodeRef>PUR-PR-003</bpmn:flowNodeRef>",
            "<bpmn:flowNodeRef>Activity_1x</bpmn:flowNodeRef>",
        ),
    )
    embedder = FakeEmbedder(similar("Review purchase request", "Approve purchase request", 0.754))

    result = diff_xml(P2P, new, embedder)

    assert [(a.old_key, a.new_key) for a in result.matching.ambiguous] == [
        ("PUR-PR-003", "Activity_1x")
    ]
    flagged = {c.type for c in result.changes if c.needs_human}
    assert {"ACTIVITY_ADDED", "ACTIVITY_REMOVED"} <= flagged

    confirmed = diff_xml(P2P, new, embedder, confirmed={"PUR-PR-003": "Activity_1x"})
    assert [c.type for c in confirmed.changes] == ["ACTIVITY_RENAMED"]


def test_change_ids_are_stable_between_runs() -> None:
    new = edited(('name="Review purchase request"', 'name="Approve purchase request"'))

    assert [c.id for c in diff_xml(P2P, new).changes] == [c.id for c in diff_xml(P2P, new).changes]


def test_diff_of_a_large_diagram_stays_fast() -> None:
    import time

    def chain(count: int) -> bytes:
        nodes: list = [("S", "startEvent", "")]  # type: ignore[type-arg]
        flows: list = []  # type: ignore[type-arg]
        previous = "S"
        for i in range(count):
            nodes += [
                (f"x{i}", "exclusiveGateway", ""),
                (f"a{i}", "task", f"Left {i}"),
                (f"b{i}", "task", f"Right {i}"),
                (f"y{i}", "exclusiveGateway", ""),
            ]
            flows += [
                (previous, f"x{i}"),
                (f"x{i}", f"a{i}"),
                (f"x{i}", f"b{i}"),
                (f"a{i}", f"y{i}"),
                (f"b{i}", f"y{i}"),
            ]
            previous = f"y{i}"
        return bpmn(nodes, flows)

    xml = chain(600)  # roughly the 887 KB case that took 7.7 s before indexing
    started = time.perf_counter()
    result = diff_xml(xml, xml)
    elapsed = time.perf_counter() - started

    assert result.changes == ()
    assert elapsed < 2.0, elapsed


def test_swapping_two_neighbouring_steps_is_reported_once() -> None:
    old = bpmn(
        [
            ("A", "task", "Receive"),
            ("X", "task", "Check"),
            ("B", "task", "Pack"),
            ("C", "task", "Ship"),
        ],
        [("A", "X"), ("X", "B"), ("B", "C")],
    )
    new = bpmn(
        [
            ("A", "task", "Receive"),
            ("X", "task", "Check"),
            ("B", "task", "Pack"),
            ("C", "task", "Ship"),
        ],
        [("A", "B"), ("B", "X"), ("X", "C")],
    )

    result = diff_xml(old, new)

    (move,) = of_type(result, "MOVE_TASK")
    assert move.summary == 'Swapped "Check" and "Pack".'
    assert all(c.covered_by == move.id for c in result.changes if c.category == "relation")


def test_inserting_after_a_merge_claims_every_incoming_branch() -> None:
    nodes = [
        ("A", "task", "Card"),
        ("B", "task", "Cash"),
        ("J", "exclusiveGateway", ""),
        ("C", "task", "Receipt"),
    ]
    old = bpmn(nodes, [("A", "J"), ("B", "J"), ("J", "C")])
    new = bpmn(
        [*nodes, ("X", "task", "Record payment")], [("A", "J"), ("B", "J"), ("J", "X"), ("X", "C")]
    )

    result = diff_xml(old, new)

    (insert,) = of_type(result, "INSERT_TASK")
    assert insert.summary == 'Inserted "Record payment" after "Card" and "Cash", before "Receipt".'
    assert [c.type for c in result.changes if c.covered_by is None] == ["INSERT_TASK"]


def test_new_branch_claims_the_step_it_leads_to() -> None:
    new = edited(
        (
            '<bpmn:endEvent id="P2P-END-REJECTED"',
            '<bpmn:userTask id="PUR-PR-004" name="Revise purchase request" />'
            '<bpmn:endEvent id="P2P-END-REJECTED"',
        ),
        (
            '<bpmn:sequenceFlow id="FLOW-P2P-007"',
            '<bpmn:sequenceFlow id="FLOW-REV" name="Needs revision" '
            'sourceRef="GW-P2P-APPROVED" targetRef="PUR-PR-004" />'
            '<bpmn:sequenceFlow id="FLOW-P2P-007"',
        ),
    )

    result = diff_xml(P2P, new)

    (branch,) = of_type(result, "ADD_BRANCH")
    (added,) = of_type(result, "ACTIVITY_ADDED")
    assert added.covered_by == branch.id
    assert {item.layer for item in branch.checklist} >= {"ui", "api", "state", "test"}


def test_condition_change_is_kept_when_the_routing_type_changes_too() -> None:
    nodes = [
        ("A", "task", "Check"),
        ("g", "exclusiveGateway", ""),
        ("B", "task", "B"),
        ("C", "task", "C"),
        ("j", "exclusiveGateway", ""),
        ("D", "task", "D"),
    ]
    old = bpmn(
        nodes, [("A", "g"), ("g", "B", "x &gt; 1"), ("g", "C"), ("B", "j"), ("C", "j"), ("j", "D")]
    )
    new_nodes = [n if n[0] not in ("g", "j") else (n[0], "inclusiveGateway", "") for n in nodes]
    new = bpmn(
        new_nodes,
        [("A", "g"), ("g", "B", "x &gt; 2"), ("g", "C"), ("B", "j"), ("C", "j"), ("j", "D")],
    )

    result = diff_xml(old, new)

    kinds = {(c.type, c.details.get("target")) for c in result.changes}
    assert ("RELATION_TYPE_CHANGED", "B") in kinds
    assert ("CONDITION_CHANGED", "B") in kinds


def test_moving_a_task_in_front_of_a_decision_is_one_move_not_branch_changes() -> None:
    p2p = Path(__file__).parents[1] / "fixtures/bpmn/simple-erp/l2-procure-to-pay.bpmn"
    edit = BpmnEdit(p2p.read_bytes(), "P2P-L2-001").move(
        "PUR-PR-002", "PUR-PR-003", "GW-P2P-APPROVED"
    )
    old = parse_bpmn(p2p.read_bytes()).process("P2P-L2-001")
    new = parse_bpmn(edit.xml()).process("P2P-L2-001")
    assert old and new

    changes = top_level(diff_processes(old, new, None, MatchSettings()).changes)

    assert [c.type for c in changes] == ["MOVE_TASK"]


def test_redrawing_a_diagram_with_new_ids_changes_nothing() -> None:
    p2p = Path(__file__).parents[1] / "fixtures/bpmn/simple-erp/l2-procure-to-pay.bpmn"
    edit = BpmnEdit(p2p.read_bytes(), "P2P-L2-001")
    edit.regenerate_ids()
    old = parse_bpmn(p2p.read_bytes()).process("P2P-L2-001")
    new = parse_bpmn(edit.xml()).process("P2P-L2-001")
    assert old and new

    result = diff_processes(old, new, None, MatchSettings())

    assert result.changes == ()


def test_a_renamed_and_redrawn_task_is_offered_to_a_person() -> None:
    p2p = Path(__file__).parents[1] / "fixtures/bpmn/simple-erp/l2-procure-to-pay.bpmn"
    edit = BpmnEdit(p2p.read_bytes(), "P2P-L2-001").rename("PUR-GR-001", "Record goods receipt")
    renames = edit.regenerate_ids()
    old = parse_bpmn(p2p.read_bytes()).process("P2P-L2-001")
    new = parse_bpmn(edit.xml()).process("P2P-L2-001")
    assert old and new

    result = diff_processes(old, new, None, MatchSettings())
    (pair,) = result.matching.ambiguous
    decided = diff_processes(
        old, new, None, MatchSettings(), confirmed={pair.old_key: pair.new_key}
    )

    assert (pair.old_key, pair.new_key, pair.basis) == (
        "PUR-GR-001",
        renames["PUR-GR-001"],
        "place",
    )
    assert [c.type for c in top_level(decided.changes)] == ["ACTIVITY_RENAMED"]
