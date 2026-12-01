import pytest
from lxml import etree

from app.bpmn.parser import BpmnParseError, parse_bpmn
from tests.unit.test_semantic_contract import envelope, xml

B = "http://www.omg.org/spec/BPMN/20100524/MODEL"


def test_standardized_process_rejects_multiple_end_events():
    raw = xml(envelope()).replace(
        b"</process>",
        b'<endEvent id="extra"/><sequenceFlow id="extra_f" '
        b'sourceRef="approve" targetRef="extra"/></process>',
    )
    with pytest.raises(BpmnParseError, match="exactly one end"):
        parse_bpmn(raw)


def test_standardized_shared_end_requires_explicit_join():
    raw = xml(envelope()).replace(
        b"</process>",
        b'<sequenceFlow id="extra_f" sourceRef="approve" targetRef="e"/></process>',
    )
    with pytest.raises(BpmnParseError, match="explicit join"):
        parse_bpmn(raw)


def test_explicit_xor_finish_join_is_accepted():
    root = etree.fromstring(xml(envelope()))
    process = root.find(f"{{{B}}}process")
    for flow in process.findall(f"{{{B}}}sequenceFlow"):
        process.remove(flow)
    etree.SubElement(process, f"{{{B}}}exclusiveGateway", id="split", default="f_no")
    etree.SubElement(process, f"{{{B}}}exclusiveGateway", id="merge", gatewayDirection="Converging")
    for ident, source, target in [
        ("f_start", "s", "split"),
        ("f_yes", "split", "approve"),
        ("f_no", "split", "reject"),
        ("f_approve", "approve", "merge"),
        ("f_reject", "reject", "merge"),
        ("f_end", "merge", "e"),
    ]:
        flow = etree.SubElement(
            process, f"{{{B}}}sequenceFlow", id=ident, sourceRef=source, targetRef=target
        )
        if ident == "f_yes":
            etree.SubElement(flow, f"{{{B}}}conditionExpression").text = "approved"
    parsed = parse_bpmn(etree.tostring(root)).processes[0]
    assert parsed.element("approve").semantic_contract.actionId == "erp.pr.approve"


def test_legacy_process_remains_importable_with_multiple_ends():
    raw = xml(None).replace(b"</process>", b'<endEvent id="legacy_end"/></process>')
    assert parse_bpmn(raw).processes


def test_standardized_scope_rejects_implicit_merge_before_last_task():
    raw = xml(envelope()).replace(
        b"</process>",
        b'<sequenceFlow id="skip" sourceRef="s" targetRef="reject"/></process>',
    )
    with pytest.raises(BpmnParseError, match="explicit join"):
        parse_bpmn(raw)


def test_standardized_scope_rejects_unreachable_dangling_activity():
    raw = xml(envelope()).replace(b"</process>", b'<serviceTask id="orphan"/></process>')
    with pytest.raises(BpmnParseError, match=r"dangling|unreachable"):
        parse_bpmn(raw)


def test_join_with_unspecified_direction_cannot_have_conditional_output():
    root = etree.fromstring(xml(envelope()))
    process = root.find(f"{{{B}}}process")
    process.find(f"{{{B}}}sequenceFlow[@id='h']").set("targetRef", "merge")
    etree.SubElement(process, f"{{{B}}}exclusiveGateway", id="merge")
    etree.SubElement(
        process, f"{{{B}}}sequenceFlow", id="alternative", sourceRef="approve", targetRef="merge"
    )
    final = etree.SubElement(
        process, f"{{{B}}}sequenceFlow", id="finish", sourceRef="merge", targetRef="e"
    )
    etree.SubElement(final, f"{{{B}}}conditionExpression").text = "must not filter a join"
    with pytest.raises(BpmnParseError, match="join outgoing"):
        parse_bpmn(etree.tostring(root))
