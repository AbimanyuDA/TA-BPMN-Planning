"""Labels on invisible non-prime tasks: which stacked branching they stand for
(docs/metode-invisible-non-prime.md §4). The three stacks follow Sungkono, Sarno, Dewi & Hitam
(2026), JUTI 24(1), Algorithm 1, and Sungkono, Sarno, Onggo & Haykal (2023), GAITN, Algorithm 2:
stacked branching starts at an XOR, followed by AND (XOR-AND), by OR (XOR-OR), or by an AND block
and an OR block (AND-OR); the JOIN side mirrors the SPLIT side.
"""

from app.bpmn.activity_graph import Activity, ActivityGraph, build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.diff.describe import name_of
from tests.bpmn_builder import bpmn


def graph_of(nodes: list, flows: list) -> ActivityGraph:  # type: ignore[type-arg]
    return build_activity_graph(parse_bpmn(bpmn(nodes, flows)).processes[0])


def invisible(graph: ActivityGraph) -> dict[str, Activity]:
    return {a.key: a for a in graph.activities if a.kind == "invisible"}


def stacked(inner: str) -> tuple[list, list]:  # type: ignore[type-arg]
    """'Cuti lebih dari 5 hari?' (XOR); yes leads to a block of the given inner gateway type."""
    nodes = [
        ("S", "startEvent", "Mulai"),
        ("x1", "exclusiveGateway", "Lebih dari 5 hari?"),
        ("g1", inner, ""),
        ("HR", "task", "Verifikasi HRD"),
        ("MG", "task", "Setujui atasan"),
        ("g2", inner, ""),
        ("SH", "task", "Setujui atasan saja"),
        ("x2", "exclusiveGateway", ""),
        ("E", "endEvent", "Selesai"),
    ]
    flows = [
        ("S", "x1"),
        ("x1", "g1"),
        ("x1", "SH"),
        ("g1", "HR"),
        ("g1", "MG"),
        ("HR", "g2"),
        ("MG", "g2"),
        ("g2", "x2"),
        ("SH", "x2"),
        ("x2", "E"),
    ]
    return nodes, flows


def test_xor_followed_by_and_is_an_xor_and_stack_on_both_sides() -> None:
    taus = invisible(graph_of(*stacked("parallelGateway")))

    split, join = taus["tau:x1>g1"], taus["tau:g2>x2"]
    assert split.invisible_kind == join.invisible_kind == "non_prime"
    assert split.stack is not None and join.stack is not None
    assert (split.stack.kind, split.stack.side, split.stack.outer, split.stack.inner) == (
        "XOR-AND",
        "SPLIT",
        "x1",
        "g1",
    )
    assert (join.stack.kind, join.stack.side, join.stack.outer, join.stack.inner) == (
        "XOR-AND",
        "JOIN",
        "x2",
        "g2",
    )
    assert split.stack.partner == "tau:g2>x2" and join.stack.partner == "tau:x1>g1"
    assert split.stack.parent is None and join.stack.parent is None
    assert split.pair is not None and split.pair.name == "XOR-AND"
    assert join.pair is not None and join.pair.name == "AND-XOR"


def test_xor_followed_by_or_is_an_xor_or_stack() -> None:
    taus = invisible(graph_of(*stacked("inclusiveGateway")))

    split, join = taus["tau:x1>g1"], taus["tau:g2>x2"]
    assert split.stack is not None and split.stack.kind == "XOR-OR"
    assert join.stack is not None and join.stack.kind == "XOR-OR"
    assert split.stack.partner == "tau:g2>x2"


def test_an_xor_choosing_between_an_and_block_and_an_or_block_is_an_and_or_stack() -> None:
    # JUTI Algorithm 1, lines 24-32: two invisible tasks under one XOR, one to AND, one to OR.
    graph = graph_of(
        [
            ("S", "startEvent", "Mulai"),
            ("x1", "exclusiveGateway", "Jenis penanganan?"),
            ("a1", "parallelGateway", ""),
            ("CUT", "task", "Potong sisa cuti"),
            ("LOG", "task", "Catat riwayat"),
            ("a2", "parallelGateway", ""),
            ("o1", "inclusiveGateway", ""),
            ("MAIL", "task", "Kirim email"),
            ("CAL", "task", "Isi kalender tim"),
            ("o2", "inclusiveGateway", ""),
            ("x2", "exclusiveGateway", ""),
            ("E", "endEvent", "Selesai"),
        ],
        [
            ("S", "x1"),
            ("x1", "a1"),
            ("x1", "o1"),
            ("a1", "CUT"),
            ("a1", "LOG"),
            ("CUT", "a2"),
            ("LOG", "a2"),
            ("o1", "MAIL"),
            ("o1", "CAL"),
            ("MAIL", "o2"),
            ("CAL", "o2"),
            ("a2", "x2"),
            ("o2", "x2"),
            ("x2", "E"),
        ],
    )
    taus = invisible(graph)

    kinds = {key: (t.stack.kind, t.stack.side) for key, t in taus.items() if t.stack}
    assert kinds == {
        "tau:x1>a1": ("AND-OR", "SPLIT"),
        "tau:x1>o1": ("AND-OR", "SPLIT"),
        "tau:a2>x2": ("AND-OR", "JOIN"),
        "tau:o2>x2": ("AND-OR", "JOIN"),
    }
    stack = taus["tau:x1>o1"].stack
    assert stack is not None and (stack.inner, stack.partner) == ("o1", "tau:o2>x2")
    assert taus["tau:x1>a1"].stack is not None
    assert taus["tau:x1>a1"].stack.partner == "tau:a2>x2"


def test_a_stack_inside_another_knows_its_parent() -> None:
    # An XOR-AND whose AND block holds an XOR-OR (docs §4.4).
    graph = graph_of(
        [
            ("S", "startEvent", "Mulai"),
            ("x1", "exclusiveGateway", "Lebih dari 5 hari?"),
            ("a1", "parallelGateway", ""),
            ("HR", "task", "Verifikasi HRD"),
            ("x2", "exclusiveGateway", "Perlu dokumen?"),
            ("o1", "inclusiveGateway", ""),
            ("DOC", "task", "Unggah surat dokter"),
            ("LET", "task", "Unggah surat keterangan"),
            ("o2", "inclusiveGateway", ""),
            ("x3", "exclusiveGateway", ""),
            ("a2", "parallelGateway", ""),
            ("SH", "task", "Setujui atasan saja"),
            ("x4", "exclusiveGateway", ""),
            ("E", "endEvent", "Selesai"),
        ],
        [
            ("S", "x1"),
            ("x1", "a1"),
            ("x1", "SH"),
            ("a1", "HR"),
            ("a1", "x2"),
            ("x2", "o1"),
            ("x2", "x3"),
            ("o1", "DOC"),
            ("o1", "LET"),
            ("DOC", "o2"),
            ("LET", "o2"),
            ("o2", "x3"),
            ("x3", "a2"),
            ("HR", "a2"),
            ("a2", "x4"),
            ("SH", "x4"),
            ("x4", "E"),
        ],
    )
    taus = invisible(graph)

    outer, inner, inner_join = taus["tau:x1>a1"], taus["tau:x2>o1"], taus["tau:o2>x3"]
    assert outer.stack is not None and outer.stack.kind == "XOR-AND" and outer.stack.parent is None
    assert inner.stack is not None and inner.stack.kind == "XOR-OR"
    assert inner.stack.parent == "tau:x1>a1"
    assert inner_join.stack is not None and inner_join.stack.parent == "tau:x1>a1"
    # x2 goes straight to its join x3 when no document is needed: a prime skip, not a stack.
    assert taus["tau:x2>x3"].invisible_kind == "skip" and taus["tau:x2>x3"].stack is None
    # The XOR join x3 feeding the AND join a2 is not a stacked branching: only a connector.
    connector = taus["tau:x3>a2"]
    assert connector.invisible_kind == "connector" and connector.stack is None
    assert connector.pair is not None and connector.pair.name == "XOR-AND"


def test_other_gateway_pairs_are_connectors_named_after_the_pair() -> None:
    graph = graph_of(
        [
            ("S", "startEvent", "Mulai"),
            ("a1", "parallelGateway", ""),
            ("x1", "exclusiveGateway", "Perlu tanda tangan?"),
            ("SIG", "task", "Tanda tangan"),
            ("SKIP", "task", "Lewati"),
            ("x2", "exclusiveGateway", ""),
            ("NOTE", "task", "Catat"),
            ("a2", "parallelGateway", ""),
            ("E", "endEvent", "Selesai"),
        ],
        [
            ("S", "a1"),
            ("a1", "x1"),
            ("a1", "NOTE"),
            ("x1", "SIG"),
            ("x1", "SKIP"),
            ("SIG", "x2"),
            ("SKIP", "x2"),
            ("x2", "a2"),
            ("NOTE", "a2"),
            ("a2", "E"),
        ],
    )
    taus = invisible(graph)

    assert {k: (t.invisible_kind, t.pair.name if t.pair else None) for k, t in taus.items()} == {
        "tau:a1>x1": ("connector", "AND-XOR"),
        "tau:x2>a2": ("connector", "XOR-AND"),
    }
    assert all(t.stack is None for t in taus.values())


def test_a_gateway_that_joins_and_splits_is_cut_with_a_mixed_task() -> None:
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

    mixed = graph.activity("tau:g")
    assert mixed.invisible_kind == "mixed" and mixed.stack is None and mixed.pair is None


def test_non_prime_tasks_are_described_by_their_stack() -> None:
    taus = invisible(graph_of(*stacked("parallelGateway")))

    assert name_of(taus["tau:x1>g1"]) == "an invisible XOR-AND stack task (split side)"
    assert name_of(taus["tau:g2>x2"]) == "an invisible XOR-AND stack task (join side)"
