import re
from dataclasses import dataclass, field, replace

from lxml import etree
from pydantic import ValidationError

from app.bpmn.contracts import CONTRACT_NS, SemanticContract
from app.bpmn.model import (
    BpmnDocument,
    BpmnProcess,
    Element,
    ElementKind,
    Flow,
    MessageFlow,
    RelationType,
)
from app.bpmn.notes import with_notes
from app.bpmn.structural_scope import project_structural_scopes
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
SUBPROCESS_TAGS = frozenset({"subProcess", "adHocSubProcess", "transaction"})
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


def parse_bpmn(data: bytes, semantic_contract: dict[str, object] | None = None) -> BpmnDocument:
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
        process_warnings: list[str] = []
        try:
            projected = project_structural_scopes(element)
        except ValueError as exc:
            raise BpmnParseError(str(exc)) from exc
        removed_ids = {n.get("id") for n in element.iter() if n.get("id")} - {
            n.get("id") for n in projected.iter() if n.get("id")
        }
        if any(m.source in removed_ids or m.target in removed_ids for m in message_flows):
            raise BpmnParseError("Message flow references a structural scope or synthetic boundary")
        process = _ProcessReader(projected, process_warnings).read(
            participants.get(element.get("id", "")), message_flows
        )
        process = with_notes(process, root, element)
        embedded = element.findall(f"{_q('extensionElements')}/{{{CONTRACT_NS}}}semanticContract")
        try:
            declarations = [n for n in element.iter() if _local(n.tag) == "semanticContract"]
            if any(n.tag != f"{{{CONTRACT_NS}}}semanticContract" for n in declarations):
                raise ValueError("Unsupported semantic contract namespace")
            if len(declarations) != len(embedded):
                raise ValueError("Semantic contract must be a direct process extension")
            if len(embedded) > 1:
                raise ValueError("Multiple semantic contracts on one process")
            contract = (
                SemanticContract.model_validate_json(embedded[0].text or "") if embedded else None
            )
            if semantic_contract is not None:
                supplied = SemanticContract.model_validate(semantic_contract)
                if supplied.processId == process.id:
                    if contract is not None and contract != supplied:
                        raise ValueError("XML and sidecar semantic contracts conflict")
                    contract = supplied
            if contract is not None:
                from app.bpmn.finish_policy import validate_finish_scope

                validate_finish_scope(element)
                if contract.processId != process.id:
                    raise ValueError("Semantic contract processId does not match its BPMN process")
                by_id = {a.elementId: a for a in contract.actions}
                tasks = {e.id for e in process.elements if e.kind == "task"}
                if by_id.keys() - tasks:
                    raise ValueError("Semantic contract references unknown or non-task elements")
                ids = [e.id for e in process.elements]
                if len(ids) != len(set(ids)):
                    raise ValueError("Duplicate BPMN element ids in standardized process")
                if process_warnings:
                    raise ValueError("Standardized BPMN contains unsupported or invalid structure")
                process = replace(
                    process,
                    elements=tuple(
                        replace(e, semantic_contract=by_id.get(e.id)) for e in process.elements
                    ),
                )
        except (ValidationError, ValueError) as exc:
            raise BpmnParseError(str(exc), code="BPMN_SEMANTIC_CONTRACT_INVALID") from exc
        warnings.extend(process_warnings)
        if process.elements:
            processes.append(process)
    if semantic_contract is not None and not any(
        p.id == semantic_contract.get("processId") for p in processes
    ):
        raise BpmnParseError(
            "Sidecar references an unknown process", code="BPMN_SEMANTIC_CONTRACT_INVALID"
        )
    return BpmnDocument(processes=tuple(processes), warnings=tuple(warnings))


def _load(data: bytes) -> etree._Element:
    if len(data) > MAX_BYTES:
        raise BpmnParseError(
            f"The file is {len(data) // 1024} KB; the limit is {MAX_BYTES // 1024} KB.",
            code="BPMN_TOO_LARGE",
        )
    # BPMN never needs a DTD. The byte search is a fast path for UTF-8; the check after parsing
    # catches other encodings. Entity and network protection comes from the parser options.
    if _DOCTYPE.search(data):
        raise _doctype_error()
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
    docinfo = root.getroottree().docinfo
    if docinfo.doctype or docinfo.internalDTD is not None:
        raise _doctype_error()
    if root.tag != _q("definitions"):
        raise BpmnParseError(
            "This is XML but not a BPMN 2.0 model: the root element must be bpmn:definitions.",
            code="BPMN_NOT_BPMN",
        )
    return root


def _doctype_error() -> BpmnParseError:
    return BpmnParseError(
        "The file declares a DOCTYPE, which BPMN files never need. Remove it and try again.",
        code="BPMN_DTD_NOT_ALLOWED",
    )


def bpmn_text(data: bytes) -> str:
    """The document as text for storage and the editor; non-UTF-8 files are re-serialised."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        root = _load(data)
        body = etree.tostring(root.getroottree(), encoding="unicode")
        return f'<?xml version="1.0" encoding="UTF-8"?>\n{body}'


@dataclass
class _Subprocess:
    id: str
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
        elements = self._elements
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
                self._read_subprocess(child, node_id, tag, subprocess)
            elif tag in TASK_TAGS or tag in EVENT_TAGS or tag in GATEWAY_TYPES:
                element = self._element(child, tag, subprocess)
                self._elements.append(element)
                if subprocess and tag == "startEvent":
                    subprocess.starts.append(node_id)
                if subprocess and tag == "endEvent":
                    subprocess.ends.append(node_id)
            elif tag not in PASSIVE_TAGS and tag:
                self._warnings.append(f"Skipped unsupported element <{tag}> '{node_id}'.")

    def _read_subprocess(
        self, element: etree._Element, node_id: str, tag: str, parent: _Subprocess | None
    ) -> None:
        """The subprocess is an activity of its own, so renaming or removing it is a change.

        When expanded, flows into it enter its start events and flows out leave from its end
        events; a collapsed subprocess is a plain activity.
        """
        if element.get("triggeredByEvent") == "true":
            self._warnings.append(f"Skipped event subprocess '{node_id}'; it is not analysed yet.")
            return
        self._elements.append(self._element(element, tag, parent, kind="task"))
        sub = _Subprocess(id=node_id, name=element.get("name") or node_id)
        before = len(self._elements)
        self._read_container(element, sub)
        has_children = len(self._elements) > before
        if sub.starts and sub.ends:
            self._subprocesses[node_id] = sub
        elif has_children:
            self._warnings.append(
                f"Subprocess '{node_id}' has no start or no end event, so its inner steps are not "
                "connected to the rest of the process."
            )

    def _element(
        self,
        node: etree._Element,
        tag: str,
        sub: _Subprocess | None,
        kind: ElementKind | None = None,
    ) -> Element:
        node_id = node.get("id", "")
        if tag == "complexGateway":
            self._warnings.append(f"Gateway '{node_id}' is a complexGateway; it is treated as OR.")
        kind = kind or ("task" if tag in TASK_TAGS else "event" if tag in EVENT_TAGS else "gateway")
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
            called_element=node.get("calledElement") or None,
        )

    def _data_refs(self, node: etree._Element, association: str, ref: str) -> tuple[str, ...]:
        refs = (
            (r.text or "").strip()
            for a in node.findall(_q(association))
            for r in a.findall(_q(ref))
        )
        return tuple(self._data_names.get(r, r) for r in refs if r)

    def _rewire_subprocess_flows(self, flows: list[Flow]) -> list[Flow]:
        """Flows out of an expanded subprocess leave from its end events; it enters its starts."""
        rewired: list[Flow] = []
        for flow in flows:
            sub = self._subprocesses.get(flow.source)
            if sub is None:
                rewired.append(flow)
                continue
            rewired += [
                Flow(f"{flow.id}@{end}", end, flow.target, flow.name, flow.condition)
                for end in sub.ends
            ]
        for sub in self._subprocesses.values():
            rewired += [Flow(f"{sub.id}>enter>{start}", sub.id, start) for start in sub.starts]
        return rewired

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
