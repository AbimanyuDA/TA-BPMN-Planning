import re
from dataclasses import dataclass, field, replace

from lxml import etree

from app.bpmn.model import (
    BpmnDocument,
    BpmnProcess,
    Element,
    ElementKind,
    Flow,
    MessageFlow,
    RelationType,
)
from app.core.errors import InvalidInput

BPMN_NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"
MAX_BYTES = 5 * 1024 * 1024

TASK_TAGS = frozenset(
    {
        "task",
        "userTask",
        "serviceTask",
        "scriptTask",
        "manualTask",
        "sendTask",
        "receiveTask",
        "businessRuleTask",
        "callActivity",
    }
)
EVENT_TAGS = frozenset(
    {"startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent"}
)
GATEWAY_TYPES: dict[str, RelationType] = {
    "exclusiveGateway": "XOR",
    "parallelGateway": "AND",
    "inclusiveGateway": "OR",
    "eventBasedGateway": "XOR",  # deferred choice behaves as XOR (rule R9)
    "complexGateway": "OR",
}
SUBPROCESS_TAGS = frozenset({"subProcess", "adHocSubProcess"})
# Elements that carry no control flow of their own.
PASSIVE_TAGS = frozenset(
    {
        "sequenceFlow",
        "laneSet",
        "dataObject",
        "dataObjectReference",
        "dataStoreReference",
        "textAnnotation",
        "association",
        "documentation",
        "extensionElements",
        "ioSpecification",
        "property",
        "group",
        "category",
    }
)
_DOCTYPE = re.compile(rb"<!DOCTYPE", re.IGNORECASE)


class BpmnParseError(InvalidInput):
    code = "BPMN_INVALID"


def _local(tag: object) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _q(name: str) -> str:
    return f"{{{BPMN_NS}}}{name}"


def parse_bpmn(data: bytes) -> BpmnDocument:
    root = _load(data)
    participants = {
        p.get("processRef", ""): p.get("name") or p.get("id") or ""
        for p in root.iter(_q("participant"))
        if p.get("processRef")
    }
    message_flows = tuple(
        MessageFlow(
            id=m.get("id", ""),
            name=m.get("name", ""),
            source=m.get("sourceRef", ""),
            target=m.get("targetRef", ""),
        )
        for m in root.iter(_q("messageFlow"))
    )

    warnings: list[str] = []
    processes = []
    for element in root.findall(_q("process")):
        process = _ProcessReader(element, warnings).read(
            participants.get(element.get("id", "")), message_flows
        )
        if process.elements:
            processes.append(process)
    return BpmnDocument(processes=tuple(processes), warnings=tuple(warnings))


def _load(data: bytes) -> etree._Element:
    if len(data) > MAX_BYTES:
        raise BpmnParseError(
            f"The file is {len(data) // 1024} KB; the limit is {MAX_BYTES // 1024} KB.",
            code="BPMN_TOO_LARGE",
        )
    # BPMN never needs a DTD; refusing it outright rules out entity expansion and XXE.
    if _DOCTYPE.search(data):
        raise BpmnParseError(
            "The file declares a DOCTYPE, which BPMN files never need. Remove it and try again.",
            code="BPMN_DTD_NOT_ALLOWED",
        )
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        huge_tree=False,
        remove_comments=True,
    )
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise BpmnParseError(
            f"The file is not valid XML (line {exc.lineno}): {exc.msg}", code="BPMN_INVALID_XML"
        ) from exc
    if root.tag != _q("definitions"):
        raise BpmnParseError(
            "This is XML but not a BPMN 2.0 model: the root element must be bpmn:definitions.",
            code="BPMN_NOT_BPMN",
        )
    return root


@dataclass
class _Subprocess:
    name: str
    starts: list[str] = field(default_factory=list)
    ends: list[str] = field(default_factory=list)


class _ProcessReader:
    def __init__(self, element: etree._Element, warnings: list[str]) -> None:
        self._root = element
        self._warnings = warnings
        self._elements: list[Element] = []
        self._raw_flows: list[Flow] = []
        self._subprocesses: dict[str, _Subprocess] = {}
        self._lanes = self._read_lanes()
        self._data_names = self._read_data_names()

    def read(self, participant: str | None, message_flows: tuple[MessageFlow, ...]) -> BpmnProcess:
        self._read_container(self._root, subprocess=None)
        elements = self._rewire_subprocess_boundaries(self._elements)
        known = {e.id for e in elements}
        flows = tuple(self._valid(self._rewire_subprocess_flows(self._raw_flows), known))
        return BpmnProcess(
            id=self._root.get("id", ""),
            name=self._root.get("name", ""),
            participant=participant,
            elements=tuple(elements),
            flows=flows,
            message_flows=tuple(m for m in message_flows if m.source in known or m.target in known),
        )

    def _read_lanes(self) -> dict[str, str]:
        lanes: dict[str, str] = {}

        def walk(lane: etree._Element) -> None:
            for ref in lane.findall(_q("flowNodeRef")):
                lanes[(ref.text or "").strip()] = lane.get("name") or lane.get("id") or ""
            # Children are visited after the parent so the innermost lane wins.
            for child in lane.iterfind(f"{_q('childLaneSet')}/{_q('lane')}"):
                walk(child)

        for lane in self._root.iterfind(f"{_q('laneSet')}/{_q('lane')}"):
            walk(lane)
        return lanes

    def _read_data_names(self) -> dict[str, str]:
        objects = {o.get("id"): o.get("name", "") for o in self._root.iter(_q("dataObject"))}
        names: dict[str, str] = {}
        for tag in ("dataObjectReference", "dataStoreReference"):
            for ref in self._root.iter(_q(tag)):
                ref_id = ref.get("id", "")
                names[ref_id] = ref.get("name") or objects.get(ref.get("dataObjectRef")) or ref_id
        return names

    def _read_container(self, container: etree._Element, subprocess: _Subprocess | None) -> None:
        for child in container:
            tag = _local(child.tag)
            node_id = child.get("id", "")
            if tag == "sequenceFlow":
                self._raw_flows.append(_flow(child))
            elif tag in SUBPROCESS_TAGS:
                self._read_subprocess(child, node_id)
            elif tag in TASK_TAGS or tag in EVENT_TAGS or tag in GATEWAY_TYPES:
                element = self._element(child, tag, subprocess)
                self._elements.append(element)
                if subprocess and tag == "startEvent":
                    subprocess.starts.append(node_id)
                if subprocess and tag == "endEvent":
                    subprocess.ends.append(node_id)
            elif tag not in PASSIVE_TAGS and tag:
                self._warnings.append(f"Skipped unsupported element <{tag}> '{node_id}'.")

    def _read_subprocess(self, element: etree._Element, node_id: str) -> None:
        if element.get("triggeredByEvent") == "true":
            self._warnings.append(f"Skipped event subprocess '{node_id}'; it is not analysed yet.")
            return
        sub = _Subprocess(name=element.get("name") or node_id)
        self._subprocesses[node_id] = sub
        self._read_container(element, sub)
        if not sub.starts or not sub.ends:
            self._warnings.append(
                f"Subprocess '{node_id}' needs a start and an end event to be connected."
            )

    def _element(self, node: etree._Element, tag: str, sub: _Subprocess | None) -> Element:
        node_id = node.get("id", "")
        if tag == "complexGateway":
            self._warnings.append(f"Gateway '{node_id}' is a complexGateway; it is treated as OR.")
        kind: ElementKind = (
            "task" if tag in TASK_TAGS else "event" if tag in EVENT_TAGS else "gateway"
        )
        return Element(
            id=node_id,
            kind=kind,
            type=tag,
            name=(node.get("name") or "").strip(),
            lane=self._lanes.get(node_id),
            gateway_type=GATEWAY_TYPES.get(tag),
            default_flow=node.get("default"),
            attached_to=node.get("attachedToRef"),
            subprocess=sub.name if sub else None,
            data_inputs=self._data_refs(node, "dataInputAssociation", "sourceRef"),
            data_outputs=self._data_refs(node, "dataOutputAssociation", "targetRef"),
        )

    def _data_refs(self, node: etree._Element, association: str, ref: str) -> tuple[str, ...]:
        refs = (
            (r.text or "").strip()
            for a in node.findall(_q(association))
            for r in a.findall(_q(ref))
        )
        return tuple(self._data_names.get(r, r) for r in refs if r)

    def _rewire_subprocess_flows(self, flows: list[Flow]) -> list[Flow]:
        """A flow into a subprocess enters at its start events; a flow out leaves from its ends."""
        rewired: list[Flow] = []
        for flow in flows:
            targets = (
                self._subprocesses[flow.target].starts
                if flow.target in self._subprocesses
                else [flow.target]
            )
            sources = (
                self._subprocesses[flow.source].ends
                if flow.source in self._subprocesses
                else [flow.source]
            )
            for source in sources:
                for target in targets:
                    flow_id = (
                        flow.id
                        if (source, target) == (flow.source, flow.target)
                        else f"{flow.id}@{source}>{target}"
                    )
                    rewired.append(Flow(flow_id, source, target, flow.name, flow.condition))
        return rewired

    def _rewire_subprocess_boundaries(self, elements: list[Element]) -> list[Element]:
        result = []
        for element in elements:
            sub = self._subprocesses.get(element.attached_to or "")
            if sub and sub.starts:
                # The interrupted scope is the whole subprocess; its entry point stands in for it.
                element = replace(element, attached_to=sub.starts[0])
            result.append(element)
        return result

    def _valid(self, flows: list[Flow], known: set[str]) -> list[Flow]:
        valid = []
        for flow in flows:
            missing = [ref for ref in (flow.source, flow.target) if ref not in known]
            if missing:
                self._warnings.append(
                    f"Sequence flow '{flow.id}' points at missing element(s) {', '.join(missing)}; "
                    "it was ignored."
                )
            else:
                valid.append(flow)
        return valid


def _flow(node: etree._Element) -> Flow:
    condition = node.find(_q("conditionExpression"))
    text = (condition.text or "").strip() if condition is not None else ""
    return Flow(
        id=node.get("id", ""),
        source=node.get("sourceRef", ""),
        target=node.get("targetRef", ""),
        name=(node.get("name") or "").strip(),
        condition=text or None,
    )
