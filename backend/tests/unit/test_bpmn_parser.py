from pathlib import Path

import pytest

from app.bpmn.parser import BpmnParseError, bpmn_text, parse_bpmn
from tests.bpmn_builder import bpmn, document, process_xml

SIMPLE_ERP = Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp"


def test_parses_simple_erp_procure_to_pay() -> None:
    doc = parse_bpmn((SIMPLE_ERP / "l2-procure-to-pay.bpmn").read_bytes())

    (process,) = doc.processes
    assert process.id == "P2P-L2-001"
    assert process.participant == "Mini ERP"
    review = process.element("PUR-PR-003")
    assert (review.kind, review.type, review.name, review.lane) == (
        "task",
        "userTask",
        "Review purchase request",
        "Admin",
    )
    gateway = process.element("GW-P2P-APPROVED")
    assert (gateway.kind, gateway.gateway_type, gateway.default_flow) == (
        "gateway",
        "XOR",
        "FLOW-P2P-006",
    )
    approved = next(f for f in process.flows if f.id == "FLOW-P2P-005")
    assert approved.condition == "decision = 'APPROVED'"
    assert approved.name == "Approved"
    assert {m.id for m in process.message_flows} == {
        "MSG-P2P-001",
        "MSG-P2P-002",
        "MSG-P2P-003",
        "MSG-P2P-004",
    }


@pytest.mark.parametrize("path", sorted(SIMPLE_ERP.glob("*.bpmn")), ids=lambda p: p.name)
def test_every_simple_erp_file_parses_without_warnings(path: Path) -> None:
    doc = parse_bpmn(path.read_bytes())

    assert doc.processes
    assert doc.warnings == ()


def test_outgoing_and_incoming_follow_sequence_flows() -> None:
    doc = parse_bpmn(
        bpmn(
            [("S", "startEvent", "Start"), ("A", "task", "A"), ("E", "endEvent", "End")],
            [("S", "A"), ("A", "E")],
        )
    )

    process = doc.processes[0]
    assert [f.target for f in process.outgoing("S")] == ["A"]
    assert [f.source for f in process.incoming("E")] == ["A"]


def test_gateway_types_map_to_relation_types() -> None:
    nodes = [
        ("X", "exclusiveGateway", ""),
        ("A", "parallelGateway", ""),
        ("O", "inclusiveGateway", ""),
        ("V", "eventBasedGateway", ""),
    ]
    process = parse_bpmn(bpmn(nodes, [])).processes[0]

    assert [process.element(n[0]).gateway_type for n in nodes] == ["XOR", "AND", "OR", "XOR"]


def test_complex_gateway_is_treated_as_or_with_a_warning() -> None:
    doc = parse_bpmn(bpmn([("C", "complexGateway", "")], []))

    assert doc.processes[0].element("C").gateway_type == "OR"
    assert any("complexGateway" in w for w in doc.warnings)


def test_nested_lanes_use_the_innermost_lane() -> None:
    lanes = (
        '<bpmn:laneSet id="LS"><bpmn:lane id="L1" name="Finance">'
        "<bpmn:flowNodeRef>A</bpmn:flowNodeRef>"
        '<bpmn:childLaneSet id="CLS"><bpmn:lane id="L2" name="Payables">'
        "<bpmn:flowNodeRef>A</bpmn:flowNodeRef></bpmn:lane></bpmn:childLaneSet>"
        "</bpmn:lane></bpmn:laneSet>"
    )
    process = parse_bpmn(bpmn([("A", "userTask", "Pay")], [], extra=lanes)).processes[0]

    assert process.element("A").lane == "Payables"


def test_boundary_event_records_the_task_it_interrupts() -> None:
    nodes = [
        ("A", "userTask", "Approve"),
        ("T", "boundaryEvent", "Timeout", {"attachedToRef": "A"}),
    ]
    process = parse_bpmn(bpmn(nodes, [])).processes[0]

    assert process.element("T").attached_to == "A"
    assert process.element("T").kind == "event"


def test_data_inputs_and_outputs_resolve_to_names() -> None:
    task = (
        '<bpmn:userTask id="A" name="Create order">'
        '<bpmn:dataInputAssociation id="DI"><bpmn:sourceRef>DS</bpmn:sourceRef>'
        "</bpmn:dataInputAssociation>"
        '<bpmn:dataOutputAssociation id="DO"><bpmn:targetRef>DOR</bpmn:targetRef>'
        "</bpmn:dataOutputAssociation>"
        "</bpmn:userTask>"
        '<bpmn:dataStoreReference id="DS" name="Customers" />'
        '<bpmn:dataObjectReference id="DOR" name="Sales order" dataObjectRef="OBJ" />'
        '<bpmn:dataObject id="OBJ" />'
    )
    process = parse_bpmn(bpmn([], [], extra=task)).processes[0]

    element = process.element("A")
    assert element.data_inputs == ("Customers",)
    assert element.data_outputs == ("Sales order",)


SUBPROCESS = (
    '<bpmn:subProcess id="SP" name="Check stock">'
    '<bpmn:startEvent id="SP_S" name="" /><bpmn:task id="SP_A" name="Count" />'
    '<bpmn:endEvent id="SP_E" name="" />'
    '<bpmn:sequenceFlow id="f1" sourceRef="SP_S" targetRef="SP_A" />'
    '<bpmn:sequenceFlow id="f2" sourceRef="SP_A" targetRef="SP_E" />'
    "</bpmn:subProcess>"
)


def test_subprocess_is_an_activity_that_enters_its_inner_flow() -> None:
    nodes = [
        ("S", "startEvent", ""),
        ("B", "task", "Ship"),
        ("T", "boundaryEvent", "Timeout", {"attachedToRef": "SP"}),
    ]
    process = parse_bpmn(bpmn(nodes, [("S", "SP"), ("SP", "B")], extra=SUBPROCESS)).processes[0]

    sub = process.element("SP")
    assert (sub.kind, sub.type, sub.name) == ("task", "subProcess", "Check stock")
    assert [f.target for f in process.outgoing("S")] == ["SP"]
    assert [f.target for f in process.outgoing("SP")] == ["SP_S"]
    assert [f.source for f in process.incoming("B")] == ["SP_E"]
    assert process.element("SP_A").subprocess == "Check stock"
    assert process.element("T").attached_to == "SP"


def test_collapsed_subprocess_is_a_plain_activity() -> None:
    collapsed = '<bpmn:subProcess id="SP" name="Check stock" />'
    process = parse_bpmn(
        bpmn(
            [("S", "startEvent", ""), ("B", "task", "Ship")],
            [("S", "SP"), ("SP", "B")],
            extra=collapsed,
        )
    ).processes[0]

    assert process.element("SP").type == "subProcess"
    assert [f.target for f in process.outgoing("SP")] == ["B"]


def test_transaction_is_read_like_a_subprocess() -> None:
    transaction = SUBPROCESS.replace("subProcess", "transaction")
    doc = parse_bpmn(bpmn([("S", "startEvent", "")], [("S", "SP")], extra=transaction))

    assert doc.processes[0].element("SP").type == "transaction"
    assert doc.warnings == ()


def test_collaboration_names_each_pool_and_skips_empty_pools() -> None:
    collaboration = (
        '<bpmn:collaboration id="C">'
        '<bpmn:participant id="PA" name="Shop" processRef="P1" />'
        '<bpmn:participant id="PB" name="Warehouse" processRef="P2" />'
        '<bpmn:participant id="PC" name="Customer" />'
        "</bpmn:collaboration>"
    )
    doc = parse_bpmn(
        document(
            collaboration,
            process_xml([("A", "task", "Sell")], [], process_id="P1"),
            process_xml([("B", "task", "Pick")], [], process_id="P2"),
        )
    )

    assert [(p.id, p.participant) for p in doc.processes] == [("P1", "Shop"), ("P2", "Warehouse")]


def test_unknown_flow_node_is_kept_out_with_a_warning() -> None:
    doc = parse_bpmn(bpmn([("A", "task", "A"), ("Z", "choreographyTask", "Tx")], []))

    assert [e.id for e in doc.processes[0].elements] == ["A"]
    assert any("choreographyTask" in w and "Z" in w for w in doc.warnings)


def test_flow_to_missing_element_is_dropped_with_a_warning() -> None:
    doc = parse_bpmn(bpmn([("A", "task", "A")], [("A", "GHOST")]))

    assert doc.processes[0].flows == ()
    assert any("GHOST" in w for w in doc.warnings)


def test_doctype_is_refused_so_entities_cannot_be_expanded() -> None:
    xxe = (
        b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b'<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">&x;'
        b"</bpmn:definitions>"
    )
    with pytest.raises(BpmnParseError) as caught:
        parse_bpmn(xxe)

    assert caught.value.code == "BPMN_DTD_NOT_ALLOWED"


def test_broken_xml_reports_the_line() -> None:
    with pytest.raises(BpmnParseError) as caught:
        parse_bpmn(b"<bpmn:definitions>\n<oops")

    assert caught.value.code == "BPMN_INVALID_XML"
    assert "line" in caught.value.message


def test_non_bpmn_xml_is_rejected() -> None:
    with pytest.raises(BpmnParseError) as caught:
        parse_bpmn(b"<html><body/></html>")

    assert caught.value.code == "BPMN_NOT_BPMN"


def test_oversized_document_is_rejected_before_parsing() -> None:
    with pytest.raises(BpmnParseError) as caught:
        parse_bpmn(b" " * (5 * 1024 * 1024 + 1))

    assert caught.value.code == "BPMN_TOO_LARGE"


def test_doctype_in_utf16_is_refused_too() -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE d [<!ENTITY a "AAAA">]>'
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">'
        '<bpmn:process id="P"><bpmn:task id="T" name="&a;" /></bpmn:process></bpmn:definitions>'
    )
    with pytest.raises(BpmnParseError) as caught:
        parse_bpmn(xml.encode("utf-16"))

    assert caught.value.code == "BPMN_DTD_NOT_ALLOWED"


def test_latin1_file_is_read_and_returned_as_text() -> None:
    xml = (
        '<?xml version="1.0" encoding="ISO-8859-1"?>'
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">'
        '<bpmn:process id="P"><bpmn:task id="T" name="Café order" /></bpmn:process>'
        "</bpmn:definitions>"
    ).encode("latin-1")

    assert parse_bpmn(xml).processes[0].element("T").name == "Café order"
    text = bpmn_text(xml)
    assert "Café order" in text
    assert parse_bpmn(text.encode("utf-8")).processes[0].element("T").name == "Café order"
