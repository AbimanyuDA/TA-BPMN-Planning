import pytest
from lxml import etree

from app.bpmn.parser import BpmnParseError, bpmn_text, parse_bpmn
from app.bpmn.structural_scope import project_structural_scopes

NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"
MARK = (
    "<extensionElements>"
    '<ta:structuralScope xmlns:ta="urn:ta:bpmn:profile:0.1">diagram-group</ta:structuralScope>'
    "</extensionElements>"
)


def document(body: str) -> bytes:
    return f'<definitions xmlns="{NS}"><process id="p">{body}</process></definitions>'.encode()


def wrapper(body: str, ident: str = "w") -> str:
    return (
        f'<subProcess id="{ident}">{MARK}<startEvent id="{ident}s"/>'
        f'<sequenceFlow id="{ident}i" sourceRef="{ident}s" targetRef="a"/>{body}'
        f'<sequenceFlow id="{ident}o" sourceRef="a" targetRef="{ident}e"/>'
        f'<endEvent id="{ident}e"/>'
        f"</subProcess>"
    )


def test_projection_preserves_leaf_and_parent_guards_and_source():
    data = document(
        '<startEvent id="s"/>'
        + wrapper(
            '<userTask id="a" name="Approve"/>'
            "<laneSet>"
            '<lane id="l" name="Owner">'
            "<flowNodeRef>a</flowNodeRef>"
            "</lane>"
            "</laneSet>"
        )
        + '<endEvent id="e"/>'
        '<sequenceFlow id="in" sourceRef="s" targetRef="w" name="enter">'
        "<conditionExpression>yes</conditionExpression>"
        "</sequenceFlow>"
        '<sequenceFlow id="out" sourceRef="w" targetRef="e" name="leave">'
        "<conditionExpression>done</conditionExpression>"
        "</sequenceFlow>"
    )
    process = parse_bpmn(data).processes[0]
    assert [(e.id, e.type, e.lane) for e in process.elements if e.kind == "task"] == [
        ("a", "userTask", "Owner")
    ]
    assert [(f.id, f.source, f.target, f.condition) for f in process.flows] == [
        ("in", "s", "a", "yes"),
        ("out", "a", "e", "done"),
    ]
    assert bpmn_text(data) == data.decode()
    raw = etree.fromstring(data)[0]
    original = etree.tostring(raw)
    project_structural_scopes(raw)
    assert etree.tostring(raw) == original


@pytest.mark.parametrize("change", ["text", "duplicate", "loop", "cross"])
def test_invalid_structural_scope_fails_closed(change):
    body = wrapper('<task id="a"/>')
    if change == "text":
        body = body.replace("diagram-group", "other")
    elif change == "duplicate":
        body = body.replace(MARK, MARK + MARK)
    elif change == "loop":
        body = body.replace(MARK, MARK + "<standardLoopCharacteristics/>")
    else:
        body = body.replace('targetRef="a"', 'targetRef="outside"')
    with pytest.raises(BpmnParseError):
        parse_bpmn(
            document(
                '<task id="before"/>' + body + '<task id="after"/>'
                '<sequenceFlow id="i" sourceRef="before" targetRef="w"/>'
                '<sequenceFlow id="o" sourceRef="w" targetRef="after"/>'
            )
        )


def test_nested_scopes_preserve_candidates():
    inner = wrapper('<task id="a"/>', "inner")
    outer = wrapper(inner, "outer").replace('targetRef="a"', 'targetRef="inner"', 1)
    outer = outer.replace('id="outero" sourceRef="a"', 'id="outero" sourceRef="inner"')
    data = document(
        '<task id="before"/>' + outer + '<task id="after"/>'
        '<sequenceFlow id="i" sourceRef="before" targetRef="outer"/>'
        '<sequenceFlow id="o" sourceRef="outer" targetRef="after"/>'
    )
    process = parse_bpmn(data).processes[0]
    assert {e.id for e in process.elements} == {"before", "a", "after"}
    assert {(f.source, f.target) for f in process.flows} == {("before", "a"), ("a", "after")}


def test_unmarked_subprocess_remains_an_activity():
    data = document(
        '<task id="before"/>'
        + wrapper('<task id="a"/>').replace(MARK, "")
        + '<task id="after"/><sequenceFlow id="i" sourceRef="before" targetRef="w"/>'
        '<sequenceFlow id="o" sourceRef="w" targetRef="after"/>'
    )
    assert {e.id for e in parse_bpmn(data).processes[0].elements if e.kind == "task"} == {
        "before",
        "w",
        "a",
        "after",
    }


def test_scope_inside_real_loop_keeps_leaf_lane():
    body = wrapper(
        '<task id="a"/><laneSet><lane id="l" name="Owner">'
        "<flowNodeRef>a</flowNodeRef></lane></laneSet>"
    )
    data = document(
        '<subProcess id="loop"><standardLoopCharacteristics/>'
        '<startEvent id="ls"/>' + body + '<endEvent id="le"/>'
        '<sequenceFlow id="i" sourceRef="ls" targetRef="w"/>'
        '<sequenceFlow id="o" sourceRef="w" targetRef="le"/></subProcess>'
    )
    process = parse_bpmn(data).processes[0]
    assert {e.id for e in process.elements if e.kind == "task"} == {"loop", "a"}
    assert next(e for e in process.elements if e.id == "a").lane == "Owner"


@pytest.mark.parametrize(
    "extra,attributes",
    [
        ('<boundaryEvent id="boundary" attachedToRef="w"/>', ""),
        ("", 'isForCompensation="true"'),
        ("", 'startQuantity="2"'),
        ("", 'completionQuantity="0"'),
        ('<property id="property"/>', ""),
        ("<ioSpecification/>", ""),
        (
            '<extensionElements><vendor:execution xmlns:vendor="urn:vendor"/></extensionElements>',
            "",
        ),
    ],
)
def test_marked_scope_cannot_discard_activity_semantics(extra, attributes):
    scope = wrapper('<task id="a"/>').replace(
        '<subProcess id="w">', f'<subProcess id="w" {attributes}>'
    )
    if extra.startswith("<boundaryEvent"):
        scope += extra
    else:
        scope = scope.replace("</subProcess>", extra + "</subProcess>")
    data = document(
        '<task id="before"/>' + scope + '<task id="after"/>'
        '<sequenceFlow id="i" sourceRef="before" targetRef="w"/>'
        '<sequenceFlow id="o" sourceRef="w" targetRef="after"/>'
    )
    with pytest.raises(BpmnParseError):
        parse_bpmn(data)


@pytest.mark.parametrize("endpoint", ["w", "ws", "we"])
def test_message_flow_cannot_reference_removed_scope_nodes(endpoint):
    data = message_document(endpoint)
    with pytest.raises(BpmnParseError):
        parse_bpmn(data)


def message_document(endpoint: str) -> bytes:
    data = document(
        '<task id="before"/>' + wrapper('<task id="a"/>') + '<task id="after"/>'
        '<sequenceFlow id="i" sourceRef="before" targetRef="w"/>'
        '<sequenceFlow id="o" sourceRef="w" targetRef="after"/>'
    )
    return data.replace(
        b"</definitions>",
        (
            '<collaboration id="collab"><messageFlow id="message" sourceRef="external" '
            f'targetRef="{endpoint}"/></collaboration></definitions>'
        ).encode(),
    )


def test_message_flow_to_structural_scope_leaf_is_preserved():
    process = parse_bpmn(message_document("a")).processes[0]
    assert [(flow.id, flow.source, flow.target) for flow in process.message_flows] == [
        ("message", "external", "a")
    ]
