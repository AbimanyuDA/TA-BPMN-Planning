from datetime import UTC, datetime

from app.bpmn.activity_graph import build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.diff.differ import diff_processes
from app.diff.matcher import MatchSettings
from app.mapping.models import LinkView, Target
from app.plans.context import affected_tasks, open_decisions, relevant_links, top_level
from tests.bpmn_builder import bpmn
from tests.unit.test_matcher import FakeEmbedder

SETTINGS = MatchSettings(0.85, 0.65)
BASE = [
    ("s", "startEvent", "Need"),
    ("A", "userTask", "Create request"),
    ("B", "userTask", "Submit request"),
    ("C", "userTask", "Review request"),
    ("e", "endEvent", "Done"),
]
BASE_FLOWS = [("s", "A"), ("A", "B"), ("B", "C"), ("C", "e")]


def diff(new_nodes: list, new_flows: list):  # type: ignore[no-untyped-def,type-arg]
    old = parse_bpmn(bpmn(BASE, BASE_FLOWS)).processes[0]
    new = parse_bpmn(bpmn(new_nodes, new_flows)).processes[0]
    result = diff_processes(old, new, FakeEmbedder(), SETTINGS)
    return result, build_activity_graph(old), build_activity_graph(new)


def link(activity: str, ref: str, status: str = "confirmed", stale: bool = False) -> LinkView:
    return LinkView(
        id=f"{activity}-{ref}",
        activity_id=activity,
        layer="api",  # type: ignore[arg-type]
        target=Target(kind="table", ref=ref),
        status=status,  # type: ignore[arg-type]
        source="manual",
        confidence=None if status == "confirmed" else 0.7,
        reason="",
        location=None,
        stale=stale,
        updated_at=datetime(2026, 10, 14, tzinfo=UTC),
    )


def test_an_inserted_task_brings_its_neighbours_from_the_baseline() -> None:
    nodes = [*BASE[:3], ("X", "userTask", "Check budget"), *BASE[3:]]
    flows = [("s", "A"), ("A", "B"), ("B", "X"), ("X", "C"), ("C", "e")]
    result, old, new = diff(nodes, flows)

    (insert,) = [c for c in top_level(result.changes) if c.type == "INSERT_TASK"]
    tasks = affected_tasks(insert, old, new, result.matching)

    assert [(t.key, t.role, t.in_baseline) for t in tasks] == [
        ("X", "new", False),
        ("B", "neighbour", True),
        ("C", "neighbour", True),
    ]


def test_a_removed_task_is_changed_and_its_neighbours_come_along() -> None:
    nodes = [BASE[0], BASE[1], BASE[3], BASE[4]]
    flows = [("s", "A"), ("A", "C"), ("C", "e")]
    result, old, new = diff(nodes, flows)

    change = next(c for c in top_level(result.changes) if c.old_key == "B")
    tasks = affected_tasks(change, old, new, result.matching)

    assert ("B", "changed") in [(t.key, t.role) for t in tasks]
    assert {t.key for t in tasks if t.role == "neighbour"} == {"A", "C"}


def test_links_are_ordered_by_trust_and_stale_or_rejected_ones_dropped() -> None:
    nodes = [*BASE[:3], ("X", "userTask", "Check budget"), *BASE[3:]]
    flows = [("s", "A"), ("A", "B"), ("B", "X"), ("X", "C"), ("C", "e")]
    result, old, new = diff(nodes, flows)
    insert = next(c for c in top_level(result.changes) if c.type == "INSERT_TASK")
    tasks = affected_tasks(insert, old, new, result.matching)

    links = relevant_links(
        tasks,
        [
            link("B", "suggested_table", "suggested"),
            link("C", "confirmed_table"),
            link("B", "rejected_table", "rejected"),
            link("C", "stale_table", stale=True),
            link("A", "unrelated_table"),
        ],
    )

    assert [x.target.ref for x in links] == ["confirmed_table", "suggested_table"]


def test_gateways_without_a_clear_reading_are_noted_when_a_change_touches_them() -> None:
    nodes = [
        *BASE[:3],
        ("g", "inclusiveGateway", "Checks"),
        ("X", "userTask", "Check budget"),
        ("j", "exclusiveGateway", "Merge"),
        *BASE[3:],
    ]
    flows = [
        ("s", "A"), ("A", "B"), ("B", "g"), ("g", "X", "budget"), ("g", "j", "none"),
        ("X", "j"), ("j", "C"), ("C", "e"),
    ]  # fmt: skip
    result, _, _ = diff(nodes, flows)
    flagged = [r.element_id for r in result.relations if r.needs_human_review]

    open_items = open_decisions(result, {}, "en")
    answered = open_decisions(
        result, dict.fromkeys(flagged, "Only budgets above 10M need the check."), "en"
    )

    gateways = [n for n in open_items if n.kind == "unclear_gateway"]
    assert flagged and {n.element for n in gateways} == set(flagged)
    assert all("check with the user" in n.message for n in gateways)
    assert not [n for n in answered if n.kind == "unclear_gateway"]


def test_undecided_similar_names_are_noted_with_the_reading_the_plan_takes() -> None:
    embedder = FakeEmbedder({"Submit request": [1.0, 0.0], "Send request": [0.75, 0.66]})
    old = parse_bpmn(bpmn(BASE, BASE_FLOWS)).processes[0]
    renamed = [BASE[0], BASE[1], ("B2", "userTask", "Send request"), *BASE[3:]]
    new = parse_bpmn(bpmn(renamed, [("s", "A"), ("A", "B2"), ("B2", "C"), ("C", "e")])).processes[0]

    result = diff_processes(old, new, embedder, SETTINGS)

    notes = open_decisions(result, {}, "id")
    assert [(n.kind, n.element) for n in notes] == [("unclear_match", "B2")]
    assert '"Submit request" dihapus dan "Send request" ditambahkan' in notes[0].message
    assert "Konfirmasi ke user" in notes[0].message
