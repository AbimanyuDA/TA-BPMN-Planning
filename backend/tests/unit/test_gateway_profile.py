"""The declared TA profile must reject partial and mismatched gateway blocks."""

import pytest
from lxml import etree

from app.bpmn.parser import BpmnParseError, parse_bpmn
from tests.unit.test_semantic_contract import envelope, xml

B = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"


def branching(*, partial: bool = False, parallel_join: bool = False) -> bytes:
    root = etree.fromstring(xml(envelope()))
    process = root.find(B + "process")
    for flow in process.findall(B + "sequenceFlow"):
        process.remove(flow)
    etree.SubElement(process, B + "exclusiveGateway", id="choice", default="default")
    etree.SubElement(
        process, B + ("parallelGateway" if parallel_join else "exclusiveGateway"), id="join"
    )
    edges = [
        ("start", "s", "choice"),
        ("yes", "choice", "approve"),
        ("default", "choice", "reject"),
        ("approve_join", "approve", "join"),
        ("reject_join", "reject", "join"),
        ("end", "join", "e"),
    ]
    if partial:
        etree.SubElement(process, B + "serviceTask", id="failure")
        etree.SubElement(process, B + "serviceTask", id="shared_effect")
        etree.SubElement(process, B + "exclusiveGateway", id="outer_join")
        edges[-1] = ("shared", "join", "shared_effect")
        edges += [
            ("failure_choice", "choice", "failure"),
            ("failure_end", "failure", "outer_join"),
            ("effect_end", "shared_effect", "outer_join"),
            ("end", "outer_join", "e"),
        ]
    for ident, source, target in edges:
        flow = etree.SubElement(
            process, B + "sequenceFlow", id=ident, sourceRef=source, targetRef=target
        )
        if source == "choice" and ident != "default":
            etree.SubElement(flow, B + "conditionExpression").text = ident
    return etree.tostring(root)


def test_standardized_profile_rejects_partial_choice_merge():
    with pytest.raises(BpmnParseError, match=r"unpaired|region"):
        parse_bpmn(branching(partial=True))


def test_standardized_profile_rejects_xor_closed_by_parallel_join():
    with pytest.raises(BpmnParseError, match="split type"):
        parse_bpmn(branching(parallel_join=True))


def test_standardized_profile_accepts_paired_xor_and_retains_action_ids():
    process = parse_bpmn(branching()).processes[0]
    assert process.element("approve").semantic_contract.actionId == "erp.pr.approve"
    assert process.element("reject").semantic_contract.actionId == "erp.pr.reject"


def test_foreign_gateway_element_fails_as_parse_error():
    raw = xml(envelope()).replace(
        b"</process>", b'<customGateway xmlns="urn:unsupported" id="foreign"/></process>'
    )
    with pytest.raises(BpmnParseError, match="unsupported"):
        parse_bpmn(raw)
