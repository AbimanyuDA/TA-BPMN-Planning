from pathlib import Path

from app.bpmn.parser import parse_bpmn
from app.bpmn.relations import GatewayRule, classify_relations
from tests.bpmn_builder import bpmn

SIMPLE_ERP = Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp"


def classify(nodes: list, flows: list) -> dict[str, GatewayRule]:  # type: ignore[type-arg]
    process = parse_bpmn(bpmn(nodes, flows)).processes[0]
    return {rule.element_id: rule for rule in classify_relations(process)}


def block(kind: str, branches: int = 2) -> tuple[list, list]:  # type: ignore[type-arg]
    names = [f"B{i}" for i in range(branches)]
    nodes = [
        ("A", "task", "A"),
        ("s", kind, ""),
        *[(n, "task", n) for n in names],
        ("j", kind, ""),
        ("C", "task", "C"),
    ]
    flows = [("A", "s"), ("j", "C"), *[("s", n) for n in names], *[(n, "j") for n in names]]
    return nodes, flows


def test_structured_and_block_is_parallel_split_and_synchronization() -> None:
    rules = classify(*block("parallelGateway"))

    assert (rules["s"].rule_id, rules["s"].paired_with) == ("R4", "j")
    assert (rules["j"].rule_id, rules["j"].paired_with) == ("R5", "s")
    assert not rules["s"].needs_human_review


def test_structured_or_block_is_multi_choice_and_synchronizing_merge() -> None:
    rules = classify(*block("inclusiveGateway", branches=3))

    assert (rules["s"].rule_id, rules["j"].rule_id) == ("R6", "R7")


def test_xor_split_needs_no_explicit_join() -> None:
    rules = classify(
        [
            ("A", "task", "A"),
            ("x", "exclusiveGateway", ""),
            ("E1", "endEvent", ""),
            ("E2", "endEvent", ""),
        ],
        [("A", "x"), ("x", "E1"), ("x", "E2")],
    )

    assert rules["x"].rule_id == "R2"
    assert not rules["x"].needs_human_review


def test_simple_erp_approval_is_exclusive_choice_and_receiving_loop_is_a_cycle() -> None:
    process = parse_bpmn((SIMPLE_ERP / "l2-procure-to-pay.bpmn").read_bytes()).processes[0]
    rules = {rule.element_id: rule for rule in classify_relations(process)}

    assert rules["GW-P2P-APPROVED"].rule_id == "R2"
    assert rules["GW-P2P-RECEIVE-MERGE"].rule_id == "R8"
    assert rules["GW-P2P-RECEIVED"].change_pattern == "redo"
    assert not any(rule.needs_human_review for rule in rules.values())


def test_branch_straight_to_the_join_marks_a_skip() -> None:
    rules = classify(
        [
            ("A", "task", "A"),
            ("x", "exclusiveGateway", ""),
            ("B", "task", "B"),
            ("y", "exclusiveGateway", ""),
            ("C", "task", "C"),
        ],
        [("A", "x"), ("x", "B"), ("x", "y"), ("B", "y"), ("y", "C")],
    )

    assert (rules["x"].rule_id, rules["x"].change_pattern) == ("R2", "skip")


def test_event_based_gateway_is_deferred_choice() -> None:
    rules = classify(
        [
            ("A", "task", "A"),
            ("v", "eventBasedGateway", ""),
            ("M", "intermediateCatchEvent", "Paid"),
            ("T", "intermediateCatchEvent", "Timeout"),
        ],
        [("A", "v"), ("v", "M"), ("v", "T")],
    )

    assert rules["v"].rule_id == "R9"


def test_boundary_event_is_an_interrupting_path() -> None:
    rules = classify(
        [("A", "userTask", "Approve"), ("T", "boundaryEvent", "Timeout", {"attachedToRef": "A"})],
        [],
    )

    assert rules["T"].rule_id == "R10"


def test_known_stacked_gateways_are_recognised_not_flagged() -> None:
    rules = classify(
        [
            ("A", "task", "A"),
            ("x", "exclusiveGateway", ""),
            ("p", "parallelGateway", ""),
            ("B", "task", "B"),
            ("C", "task", "C"),
            ("q", "parallelGateway", ""),
            ("y", "exclusiveGateway", ""),
            ("D", "task", "D"),
            ("Z", "task", "Z"),
        ],
        [
            ("A", "x"),
            ("x", "p"),
            ("x", "D"),
            ("p", "B"),
            ("p", "C"),
            ("B", "q"),
            ("C", "q"),
            ("q", "y"),
            ("D", "y"),
            ("y", "Z"),
        ],
    )

    assert rules["x"].stack == "XOR>AND"
    assert rules["x"].category == "stack"
    assert not rules["x"].needs_human_review
    assert rules["p"].rule_id == "R4"


def test_and_split_without_a_join_is_left_to_a_human() -> None:
    rules = classify(
        [
            ("A", "task", "A"),
            ("p", "parallelGateway", ""),
            ("E1", "endEvent", ""),
            ("E2", "endEvent", ""),
        ],
        [("A", "p"), ("p", "E1"), ("p", "E2")],
    )

    assert rules["p"].needs_human_review
    assert rules["p"].rule_id is None


def test_and_join_fed_from_outside_its_split_is_non_free_choice() -> None:
    nodes, flows = block("parallelGateway")
    nodes += [("X", "startEvent", ""), ("O", "task", "Outside")]
    flows += [("X", "O"), ("O", "j")]

    rules = classify(nodes, flows)

    assert rules["j"].needs_human_review
    assert "non-free-choice" in rules["j"].rationale
    assert rules["s"].needs_human_review
