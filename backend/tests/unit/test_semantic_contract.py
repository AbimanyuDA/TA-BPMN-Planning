import json
from copy import deepcopy

import pytest

from app.agents.mapper.candidates import task_context
from app.agents.mapper.prompts import user_prompt
from app.bpmn.activity_graph import build_activity_graph
from app.bpmn.parser import BpmnParseError, parse_bpmn
from app.diff.differ import diff_processes
from app.diff.matcher import MatchSettings


def envelope():
    return {
        "profile": "TA-BPMN-0.1",
        "modelId": "review",
        "processId": "p",
        "actions": [
            {
                "elementId": "approve",
                "actionId": "erp.pr.approve",
                "roles": ["SUPER_ADMIN"],
                "inputs": {"type": "object"},
                "outputs": {"type": "object"},
                "preconditions": [],
                "postconditions": [{"state": "APPROVED"}],
                "effects": ["update status"],
                "errors": [],
                "transaction": {"atomic": True},
                "ui": {"trigger": "button"},
                "acceptanceCriteria": ["Authorized transition changes state"],
            },
            {
                "elementId": "reject",
                "actionId": "erp.pr.reject",
                "roles": ["SUPER_ADMIN"],
                "inputs": {"type": "object"},
                "outputs": {"type": "object"},
                "preconditions": [],
                "postconditions": [],
                "effects": [],
                "errors": [],
                "transaction": {"atomic": True},
                "ui": {"trigger": "button"},
                "acceptanceCriteria": ["Authorized transition changes state"],
            },
        ],
    }


def xml(contract):
    metadata = (
        ""
        if contract is None
        else (
            '<extensionElements><ta:semanticContract xmlns:ta="urn:ta:bpmn:profile:0.1">'
            + json.dumps(contract)
            + "</ta:semanticContract></extensionElements>"
        )
    )
    return (
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">'
        '<process id="p">' + metadata + '<startEvent id="s"/>'
        '<userTask id="approve" name="Review PR"/><userTask id="reject" name="Review PR"/>'
        '<endEvent id="e"/><sequenceFlow id="f" sourceRef="s" targetRef="approve"/>'
        '<sequenceFlow id="g" sourceRef="approve" targetRef="reject"/>'
        '<sequenceFlow id="h" sourceRef="reject" targetRef="e"/></process></definitions>'
    ).encode()


def test_contract_survives_graph_mapper_and_metadata_diff():
    old = parse_bpmn(xml(envelope())).processes[0]
    context = task_context(build_activity_graph(old), "approve", "Review")
    assert context.semantic_contract.actionId == "erp.pr.approve"
    assert "SUPER_ADMIN" in user_prompt(context, [])
    assert "erp.pr.approve" in context.search_text
    changed = envelope()
    changed["actions"][0]["roles"] = ["STAFF"]
    changed["actions"][0]["inputs"] = {"type": "object", "required": ["reason"]}
    changed["actions"][0]["postconditions"] = [{"state": "REVIEWED"}]
    changed["actions"][0]["effects"] = ["record audit"]
    new = parse_bpmn(xml(changed)).processes[0]
    result = diff_processes(old, new, None, MatchSettings())
    change = next(c for c in result.changes if c.type == "SEMANTIC_CONTRACT_CHANGED")
    assert change.old_key == change.new_key == "approve"
    assert change.details["to"]["roles"] == ["STAFF"]
    assert change.details["to"]["postconditions"] == [{"state": "REVIEWED"}]
    assert not result.matching.ambiguous


def test_trace_and_layout_are_not_business_changes():
    original = envelope()
    changed = deepcopy(original)
    changed["provenance"] = {"commit": "different"}
    changed["implementationTrace"] = {"approve": {"symbol": "TransitionRequest", "hash": "new"}}
    before = parse_bpmn(xml(original)).processes[0]
    after = parse_bpmn(
        xml(changed).replace(b"</definitions>", b'<layout x="80"/></definitions>')
    ).processes[0]
    assert not diff_processes(before, after, None, MatchSettings()).changes


@pytest.mark.parametrize("mutation", ["profile", "element", "process", "duplicate", "unknown"])
def test_declared_contract_fails_closed(mutation):
    contract = envelope()
    if mutation == "profile":
        contract["profile"] = "future"
    elif mutation == "element":
        contract["actions"][0]["elementId"] = "missing"
    elif mutation == "process":
        contract["processId"] = "other"
    elif mutation == "duplicate":
        contract["actions"][1]["actionId"] = contract["actions"][0]["actionId"]
    else:
        contract["typo"] = True
    with pytest.raises(BpmnParseError):
        parse_bpmn(xml(contract))


def test_legacy_xml_still_parses():
    assert len(parse_bpmn(xml(None)).processes[0].elements) == 4


def test_standardized_ids_do_not_fall_back_to_name_matching():
    before = parse_bpmn(xml(envelope())).processes[0]
    changed = envelope()
    changed["actions"][0]["elementId"] = "replacement"
    after = parse_bpmn(
        xml(changed)
        .replace(b'id="approve"', b'id="replacement"')
        .replace(b'Ref="approve"', b'Ref="replacement"')
    ).processes[0]
    result = diff_processes(before, after, None, MatchSettings())
    assert "approve" in result.matching.unmatched_old
    assert "replacement" in result.matching.unmatched_new


def test_sidecar_and_xml_conflict_rejected():
    changed = envelope()
    changed["actions"][0]["roles"] = ["STAFF"]
    with pytest.raises(BpmnParseError):
        parse_bpmn(xml(envelope()), semantic_contract=changed)
    parsed = parse_bpmn(xml(None), semantic_contract=envelope())
    assert parsed.processes[0].element("approve").semantic_contract.actionId == "erp.pr.approve"


def test_unsupported_contract_namespace_rejected():
    with pytest.raises(BpmnParseError):
        parse_bpmn(xml(envelope()).replace(b"urn:ta:bpmn:profile:0.1", b"urn:ta:bpmn:profile:9.9"))


@pytest.mark.parametrize(
    "field", ["roles", "inputs", "outputs", "transaction", "ui", "acceptanceCriteria"]
)
def test_empty_required_business_slots_rejected(field):
    contract = envelope()
    contract["actions"][0][field] = [] if field in ("roles", "acceptanceCriteria") else {}
    with pytest.raises(BpmnParseError):
        parse_bpmn(xml(contract))


def test_contract_details_reach_planner_and_reviewer():
    from app.agents.planner.prompts import planner_messages, reviewer_messages

    old = parse_bpmn(xml(envelope())).processes[0]
    changed = envelope()
    changed["actions"][0]["roles"] = ["STAFF"]
    new = parse_bpmn(xml(changed)).processes[0]
    changes = {"c1": diff_processes(old, new, None, MatchSettings()).changes[0]}
    planner = planner_messages(
        language="en",
        process="p",
        layers=["api"],
        changes=changes,
        analyses={},
        folders={},
        evidence=[],
    )
    reviewer = reviewer_messages(
        language="en", process="p", changes=changes, gateway_notes={}, steps=[], missing=[]
    )
    for messages in (planner, reviewer):
        assert "SUPER_ADMIN" in messages[-1].content
        assert "STAFF" in messages[-1].content


def test_insert_remove_composites_keep_business_contract_for_planning():
    from app.agents.planner.prompts import planner_messages, reviewer_messages

    full = parse_bpmn(xml(envelope())).processes[0]
    contract = envelope()
    contract["actions"] = contract["actions"][:1]
    reduced_xml = xml(contract).replace(b'<userTask id="reject" name="Review PR"/>', b"")
    reduced_xml = reduced_xml.replace(b'targetRef="reject"', b'targetRef="e"')
    reduced_xml = reduced_xml.replace(
        b'<sequenceFlow id="h" sourceRef="reject" targetRef="e"/>', b""
    )
    reduced = parse_bpmn(reduced_xml).processes[0]
    for before, after, composite_type, atomic_type in (
        (reduced, full, "INSERT_TASK", "ACTIVITY_ADDED"),
        (full, reduced, "REMOVE_TASK_WITH_REWIRE", "ACTIVITY_REMOVED"),
    ):
        result = diff_processes(before, after, None, MatchSettings())
        for change_type in (composite_type, atomic_type):
            change = next(c for c in result.changes if c.type == change_type)
            assert "erp.pr.reject" in str(change.details)
        selected = {"c1": next(c for c in result.changes if c.type == composite_type)}
        planner = planner_messages(
            language="en",
            process="p",
            layers=["api"],
            changes=selected,
            analyses={},
            folders={},
            evidence=[],
        )
        reviewer = reviewer_messages(
            language="en", process="p", changes=selected, gateway_notes={}, steps=[], missing=[]
        )
        for messages in (planner, reviewer):
            assert "erp.pr.reject" in messages[-1].content


def test_legacy_warnings_do_not_reject_separate_standardized_process():
    data = xml(envelope()).replace(
        b'<process id="p">',
        b'<process id="legacy"><startEvent id="legacy_start"/><unsupported id="x"/></process>'
        b'<process id="p">',
    )
    document = parse_bpmn(data)
    assert document.warnings
    assert document.process("p").element("approve").semantic_contract.actionId == "erp.pr.approve"


@pytest.mark.asyncio
async def test_graph_rehydrates_contract_from_persisted_xml():
    from types import SimpleNamespace

    from app.processes.service import ProcessService

    class StoredXmlRepository:
        async def get(self, process_id):
            return SimpleNamespace(bpmn_process_id="p")

        async def xml(self, process_id, kind):
            return xml(envelope()).decode()

    service = ProcessService(None, StoredXmlRepository(), None, MatchSettings())
    for version in ("baseline", "draft"):
        graph = (await service.graph("registered-process", version)).activity_graph
        context = task_context(graph, "reject", "Review")
        assert context.semantic_contract.actionId == "erp.pr.reject"
        assert "SUPER_ADMIN" in user_prompt(context, [])
