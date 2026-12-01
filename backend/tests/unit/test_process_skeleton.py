from app.bpmn.parser import parse_bpmn
from app.processes.skeleton import skeleton_of
from tests.bpmn_builder import bpmn


def _design() -> bytes:
    return bpmn(
        [
            ("S", "startEvent", "HRD opens the page"),
            ("T1", "userTask", "Fill in the allowance"),
            ("T2", "serviceTask", "Save the allowance"),
            ("E", "endEvent", "Allowance saved"),
        ],
        [("S", "T1"), ("T1", "T2"), ("T2", "E")],
        process_id="P-L3-NEW",
        name="Set the allowance",
    )


def test_keeps_the_start_and_end_of_the_design_and_nothing_else() -> None:
    process = parse_bpmn(skeleton_of(_design(), "P-L3-NEW")).process("P-L3-NEW")

    assert process is not None
    assert {e.id: (e.type, e.name) for e in process.elements} == {
        "S": ("startEvent", "HRD opens the page"),
        "E": ("endEvent", "Allowance saved"),
    }
    assert [(f.source, f.target) for f in process.flows] == [("S", "E")]


def test_a_design_without_events_still_gets_a_start_and_an_end() -> None:
    raw = bpmn([("T1", "task", "Only a task")], [], process_id="P-L1-X")

    process = parse_bpmn(skeleton_of(raw, "P-L1-X")).process("P-L1-X")

    assert process is not None
    assert sorted(e.type for e in process.elements) == ["endEvent", "startEvent"]
