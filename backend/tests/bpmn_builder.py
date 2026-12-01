"""Builds small BPMN 2.0 documents for tests, so each case reads as a list of nodes and flows."""

from collections.abc import Sequence
from xml.sax.saxutils import quoteattr

NS = (
    'xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
)

Node = tuple[str, str, str] | tuple[str, str, str, dict[str, str]]
Flow = tuple[str, str] | tuple[str, str, str]


def node_xml(node: Node, inner: str = "") -> str:
    node_id, tag, name = node[0], node[1], node[2]
    attrs = node[3] if len(node) == 4 else {}  # type: ignore[misc]
    extra = "".join(f" {key}={quoteattr(value)}" for key, value in attrs.items())
    return f"<bpmn:{tag} id={quoteattr(node_id)} name={quoteattr(name)}{extra}>{inner}</bpmn:{tag}>"


def flow_xml(flow: Flow, name: str = "") -> str:
    source, target = flow[0], flow[1]
    flow_id = f"F_{source}_{target}"
    named = f" name={quoteattr(name)}" if name else ""
    if len(flow) == 3:
        condition = (
            f'<bpmn:conditionExpression xsi:type="bpmn:tFormalExpression">{flow[2]}'
            "</bpmn:conditionExpression>"
        )
        return (
            f'<bpmn:sequenceFlow id="{flow_id}"{named} sourceRef="{source}" targetRef="{target}">'
            f"{condition}</bpmn:sequenceFlow>"
        )
    return f'<bpmn:sequenceFlow id="{flow_id}"{named} sourceRef="{source}" targetRef="{target}" />'


def process_xml(
    nodes: Sequence[Node],
    flows: Sequence[Flow],
    *,
    process_id: str = "P1",
    name: str = "Process",
    lanes: dict[str, list[str]] | None = None,
    extra: str = "",
    flow_names: dict[tuple[str, str], str] | None = None,
) -> str:
    lane_xml = ""
    if lanes:
        lane_items = "".join(
            f'<bpmn:lane id="LANE_{index}" name={quoteattr(lane)}>'
            + "".join(f"<bpmn:flowNodeRef>{ref}</bpmn:flowNodeRef>" for ref in refs)
            + "</bpmn:lane>"
            for index, (lane, refs) in enumerate(lanes.items())
        )
        lane_xml = f'<bpmn:laneSet id="LS_{process_id}">{lane_items}</bpmn:laneSet>'
    names = flow_names or {}
    body = "".join(node_xml(node) for node in nodes) + "".join(
        flow_xml(f, names.get((f[0], f[1]), "")) for f in flows
    )
    return (
        f"<bpmn:process id={quoteattr(process_id)} name={quoteattr(name)}>"
        f"{lane_xml}{body}{extra}</bpmn:process>"
    )


def document(*parts: str) -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions {NS} id="D1" '
        f'targetNamespace="https://example.test">{"".join(parts)}</bpmn:definitions>'
    ).encode()


def bpmn(nodes: Sequence[Node], flows: Sequence[Flow], **kwargs: object) -> bytes:
    return document(process_xml(nodes, flows, **kwargs))  # type: ignore[arg-type]
