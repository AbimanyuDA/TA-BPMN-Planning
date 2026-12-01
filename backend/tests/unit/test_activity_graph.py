"""Reduction of a BPMN process to the activity graph G := (Y, S) of Sungkono et al.

Cases marked "paper" reproduce examples from Sungkono, Sarno, Dewi & Hitam (2026), JUTI 24(1),
§2.3 and Table 2, so the implementation can be checked against the formalism it follows.
"""

from pathlib import Path

from app.bpmn.activity_graph import ActivityGraph, build_activity_graph
from app.bpmn.parser import parse_bpmn
from tests.bpmn_builder import bpmn

SIMPLE_ERP = Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp"


def graph_of(nodes: list, flows: list) -> ActivityGraph:  # type: ignore[type-arg]
    return build_activity_graph(parse_bpmn(bpmn(nodes, flows)).processes[0])


def rels(graph: ActivityGraph) -> set[tuple[str, str, str, str]]:
    return {(r.source, r.target, r.type, r.role) for r in graph.relations if r.via == "flow"}


def test_paper_behavioural_merge_xor_split_and_join() -> None:
    # Table 2, behavioural aspect: B' := ({PC,BS,CO,PI}, {(PC,{BS,CO},XOR), ({BS,CO},PI,XOR)})
    graph = graph_of(
        [
            ("PC", "task", "Pick category"),
            ("G1", "exclusiveGateway", ""),
            ("BS", "task", "Buy stock"),
            ("CO", "task", "Check out"),
            ("G2", "exclusiveGateway", ""),
            ("PI", "task", "Pay invoice"),
        ],
        [("PC", "G1"), ("G1", "BS"), ("G1", "CO"), ("BS", "G2"), ("CO", "G2"), ("G2", "PI")],
    )

    assert {a.key for a in graph.activities} == {"PC", "BS", "CO", "PI"}
    assert rels(graph) == {
        ("PC", "BS", "XOR", "SPLIT"),
        ("PC", "CO", "XOR", "SPLIT"),
        ("BS", "PI", "XOR", "JOIN"),
        ("CO", "PI", "XOR", "JOIN"),
    }


def test_paper_and_then_xor_example() -> None:
    # §2.3: G := ({kh,kj,kl,kn,kp,kt,kr}, {(kh,{kj,kl},AND), ({kj,kl},kn,AND),
    #                                      (kn,{kp,kt},XOR), ({kp,kt},kr,XOR)})
    graph = graph_of(
        [
            ("kh", "task", "kh"),
            ("a1", "parallelGateway", ""),
            ("kj", "task", "kj"),
            ("kl", "task", "kl"),
            ("a2", "parallelGateway", ""),
            ("kn", "task", "kn"),
            ("x1", "exclusiveGateway", ""),
            ("kp", "task", "kp"),
            ("kt", "task", "kt"),
            ("x2", "exclusiveGateway", ""),
            ("kr", "task", "kr"),
        ],
        [
            ("kh", "a1"),
            ("a1", "kj"),
            ("a1", "kl"),
            ("kj", "a2"),
            ("kl", "a2"),
            ("a2", "kn"),
            ("kn", "x1"),
            ("x1", "kp"),
            ("x1", "kt"),
            ("kp", "x2"),
            ("kt", "x2"),
            ("x2", "kr"),
        ],
    )

    assert rels(graph) == {
        ("kh", "kj", "AND", "SPLIT"),
        ("kh", "kl", "AND", "SPLIT"),
        ("kj", "kn", "AND", "JOIN"),
        ("kl", "kn", "AND", "JOIN"),
        ("kn", "kp", "XOR", "SPLIT"),
        ("kn", "kt", "XOR", "SPLIT"),
        ("kp", "kr", "XOR", "JOIN"),
        ("kt", "kr", "XOR", "JOIN"),
    }


def test_paper_or_example() -> None:
    # §2.3: G := ({kh,ki,kj,kl,km}, {(kh,{ki,kj,kl},OR), ({ki,kj,kl},km,OR)})
    branches = ["ki", "kj", "kl"]
    graph = graph_of(
        [("kh", "task", "kh"), ("o1", "inclusiveGateway", "")]
        + [(b, "task", b) for b in branches]
        + [("o2", "inclusiveGateway", ""), ("km", "task", "km")],
        [("kh", "o1"), ("o2", "km")]
        + [("o1", b) for b in branches]
        + [(b, "o2") for b in branches],
    )

    assert rels(graph) == (
        {("kh", b, "OR", "SPLIT") for b in branches} | {(b, "km", "OR", "JOIN") for b in branches}
    )


def test_paper_structural_merge_stacked_xor_and_gets_invisible_non_prime_tasks() -> None:
    # Table 2, structural aspect: an XOR choice between an AND block and a plain path.
    # XOR feeds AND directly, so an invisible task separates them (GAITN's non-prime case).
    graph = graph_of(
        [
            ("PC", "task", "PC"),
            ("x1", "exclusiveGateway", ""),
            ("a1", "parallelGateway", ""),
            ("BS", "task", "BS"),
            ("CO", "task", "CO"),
            ("a2", "parallelGateway", ""),
            ("x2", "exclusiveGateway", ""),
            ("PI", "task", "PI"),
            ("SQ", "task", "Sequence path"),
        ],
        [
            ("PC", "x1"),
            ("x1", "a1"),
            ("x1", "SQ"),
            ("a1", "BS"),
            ("a1", "CO"),
            ("BS", "a2"),
            ("CO", "a2"),
            ("a2", "x2"),
            ("SQ", "x2"),
            ("x2", "PI"),
        ],
    )

    entry, exit_ = "tau:x1>a1", "tau:a2>x2"
    assert graph.activity(entry).invisible_kind == "non_prime"
    assert graph.activity(exit_).invisible_kind == "non_prime"
    assert rels(graph) == {
        ("PC", entry, "XOR", "SPLIT"),
        ("PC", "SQ", "XOR", "SPLIT"),
        (entry, "BS", "AND", "SPLIT"),
        (entry, "CO", "AND", "SPLIT"),
        ("BS", exit_, "AND", "JOIN"),
        ("CO", exit_, "AND", "JOIN"),
        (exit_, "PI", "XOR", "JOIN"),
        ("SQ", "PI", "XOR", "JOIN"),
    }


def test_split_straight_to_its_join_is_an_invisible_skip() -> None:
    graph = graph_of(
        [
            ("A", "task", "Draft"),
            ("x1", "exclusiveGateway", ""),
            ("B", "task", "Optional review"),
            ("x2", "exclusiveGateway", ""),
            ("C", "task", "Send"),
        ],
        [("A", "x1"), ("x1", "B"), ("x1", "x2"), ("B", "x2"), ("x2", "C")],
    )

    skip = graph.activity("tau:x1>x2")
    assert (skip.kind, skip.invisible_kind) == ("invisible", "skip")
    assert ("A", "tau:x1>x2", "XOR", "SPLIT") in rels(graph)
    assert ("tau:x1>x2", "C", "XOR", "JOIN") in rels(graph)


def test_loop_back_in_simple_erp_receiving_is_an_invisible_redo() -> None:
    process = parse_bpmn((SIMPLE_ERP / "l2-procure-to-pay.bpmn").read_bytes()).processes[0]
    graph = build_activity_graph(process)

    redo = graph.activity("tau:GW-P2P-RECEIVED>GW-P2P-RECEIVE-MERGE")
    assert redo.invisible_kind == "redo"
    assert ("PUR-GR-002", redo.key, "XOR", "SPLIT") in rels(graph)
    assert ("PUR-GR-002", "PUR-INV-001", "XOR", "SPLIT") in rels(graph)
    assert (redo.key, "PUR-GR-001", "XOR", "JOIN") in rels(graph)
    assert ("PUR-PO-002", "PUR-GR-001", "XOR", "JOIN") in rels(graph)


def test_gateway_that_joins_and_splits_gets_an_invisible_task_in_the_middle() -> None:
    graph = graph_of(
        [
            ("A", "task", "A"),
            ("B", "task", "B"),
            ("g", "exclusiveGateway", ""),
            ("C", "task", "C"),
            ("D", "task", "D"),
        ],
        [("A", "g"), ("B", "g"), ("g", "C"), ("g", "D")],
    )

    assert graph.activity("tau:g").invisible_kind == "mixed"
    assert rels(graph) == {
        ("A", "tau:g", "XOR", "JOIN"),
        ("B", "tau:g", "XOR", "JOIN"),
        ("tau:g", "C", "XOR", "SPLIT"),
        ("tau:g", "D", "XOR", "SPLIT"),
    }


def test_boundary_event_becomes_a_separate_exception_edge() -> None:
    graph = graph_of(
        [
            ("A", "userTask", "Approve"),
            ("T", "boundaryEvent", "Timed out", {"attachedToRef": "A"}),
            ("B", "task", "Ship"),
            ("E", "task", "Escalate"),
        ],
        [("A", "B"), ("T", "E")],
    )

    boundary = [
        (r.source, r.target, r.type, r.role) for r in graph.relations if r.via == "boundary"
    ]
    assert boundary == [("A", "T", "XOR", "SPLIT")]
    assert rels(graph) == {("A", "B", "SEQUENCE", "NONE"), ("T", "E", "SEQUENCE", "NONE")}


def test_split_relation_keeps_condition_and_label_of_its_branch() -> None:
    process = parse_bpmn((SIMPLE_ERP / "l2-procure-to-pay.bpmn").read_bytes()).processes[0]
    graph = build_activity_graph(process)

    approved = next(
        r for r in graph.relations if (r.source, r.target) == ("PUR-PR-003", "PUR-PO-001")
    )
    assert (approved.type, approved.role, approved.gateway) == ("XOR", "SPLIT", "GW-P2P-APPROVED")
    assert approved.condition == "decision = 'APPROVED'"
    assert approved.label == "Approved"


def test_activities_carry_lane_and_type_and_neighbours_are_queryable() -> None:
    process = parse_bpmn((SIMPLE_ERP / "l2-procure-to-pay.bpmn").read_bytes()).processes[0]
    graph = build_activity_graph(process)

    review = graph.activity("PUR-PR-003")
    assert (review.lane, review.type, review.name) == (
        "Admin",
        "userTask",
        "Review purchase request",
    )
    assert graph.predecessors("PUR-PR-003") == ("PUR-PR-002",)
    assert set(graph.successors("PUR-PR-003")) == {"PUR-PO-001", "P2P-END-REJECTED"}
    assert not any(a.key.startswith("GW-") for a in graph.activities)


def test_every_simple_erp_process_reduces_without_warnings() -> None:
    for path in sorted(SIMPLE_ERP.glob("*.bpmn")):
        for process in parse_bpmn(path.read_bytes()).processes:
            graph = build_activity_graph(process)
            keys = {a.key for a in graph.activities}
            assert graph.warnings == (), path.name
            assert all(r.source in keys and r.target in keys for r in graph.relations), path.name


def test_task_with_two_outgoing_flows_is_an_implicit_parallel_split() -> None:
    graph = graph_of(
        [("A", "task", "Approve"), ("B", "task", "Notify"), ("C", "task", "Order")],
        [("A", "B"), ("A", "C")],
    )

    assert rels(graph) == {("A", "B", "AND", "SPLIT"), ("A", "C", "AND", "SPLIT")}
    assert any("parallel" in w for w in graph.warnings)


def test_conditional_flows_out_of_a_task_are_an_implicit_inclusive_split() -> None:
    graph = graph_of(
        [("A", "task", "Check"), ("B", "task", "Small"), ("C", "task", "Large")],
        [("A", "B", "amount &lt; 100"), ("A", "C", "amount &gt;= 100")],
    )

    assert rels(graph) == {("A", "B", "OR", "SPLIT"), ("A", "C", "OR", "SPLIT")}


def test_task_with_two_incoming_flows_is_an_implicit_merge() -> None:
    graph = graph_of(
        [("A", "task", "A"), ("B", "task", "B"), ("D", "task", "Done")],
        [("A", "D"), ("B", "D")],
    )

    assert rels(graph) == {("A", "D", "XOR", "JOIN"), ("B", "D", "XOR", "JOIN")}


def test_gateway_looping_onto_itself_leaves_no_dangling_relation() -> None:
    graph = graph_of(
        [("A", "task", "A"), ("g", "exclusiveGateway", ""), ("B", "task", "B")],
        [("A", "g"), ("g", "g"), ("g", "B")],
    )

    keys = {a.key for a in graph.activities}
    assert all(r.source in keys and r.target in keys for r in graph.relations)


def test_two_flows_between_the_same_gateways_get_their_own_invisible_tasks() -> None:
    flows_xml = (
        '<bpmn:sequenceFlow id="f1" sourceRef="x" targetRef="y" />'
        '<bpmn:sequenceFlow id="f2" sourceRef="x" targetRef="y" />'
    )
    process = parse_bpmn(
        bpmn(
            [
                ("A", "task", "A"),
                ("x", "exclusiveGateway", ""),
                ("y", "exclusiveGateway", ""),
                ("C", "task", "C"),
            ],
            [("A", "x"), ("y", "C")],
            extra=flows_xml,
        )
    ).processes[0]
    graph = build_activity_graph(process)

    relations = [(r.source, r.target, r.type, r.role) for r in graph.relations]
    assert len(relations) == len(set(relations))


def test_large_diagram_reduces_quickly() -> None:
    import time

    nodes: list = [("S", "startEvent", "")]  # type: ignore[type-arg]
    flows: list = []  # type: ignore[type-arg]
    previous = "S"
    for i in range(400):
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
    process = parse_bpmn(bpmn(nodes, flows)).processes[0]

    started = time.perf_counter()
    graph = build_activity_graph(process)
    graph.successors("a0")
    assert time.perf_counter() - started < 1.0
