"""The ablation of docs/metode-invisible-non-prime.md §8: every invisible task between two gateways
is a generic stack task, with no kind, no stack changes and no stack checklist. Everything else,
prime tasks included, stays as it is, so a difference in results comes from stack handling alone."""

from app.bpmn.activity_graph import build_activity_graph, without_stack_labels
from app.bpmn.parser import parse_bpmn
from app.diff.differ import diff_processes
from app.diff.matcher import MatchSettings
from tests.unit.test_stack_changes import STACK_TYPES, long_leave


def diff(old: bytes, new: bytes, handling: str) -> list[str]:
    result = diff_processes(
        parse_bpmn(old).processes[0],
        parse_bpmn(new).processes[0],
        None,
        MatchSettings(stack_handling=handling),  # type: ignore[arg-type]
    )
    return [c.type for c in result.changes]


def test_generic_handling_drops_the_stack_labels_and_nothing_else() -> None:
    graph = build_activity_graph(parse_bpmn(long_leave("parallelGateway")).processes[0])
    generic = without_stack_labels(graph)

    tau = generic.activity("tau:x1>g1")
    assert tau.stack is None and tau.pair is None
    assert tau.invisible_kind == graph.activity("tau:x1>g1").invisible_kind
    assert [a.key for a in generic.activities] == [a.key for a in graph.activities]
    assert generic.relations == graph.relations


def test_generic_handling_reports_no_stack_change() -> None:
    old, new = long_leave(None), long_leave("parallelGateway")

    assert "STACK_FORMED" in diff(old, new, "full")
    generic = diff(old, new, "generic")
    assert not set(generic) & set(STACK_TYPES)
    # The task added to the block is still found.
    assert "ACTIVITY_ADDED" in generic
