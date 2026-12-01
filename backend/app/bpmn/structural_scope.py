"""Transparent analysis projection for explicitly marked diagram-only scopes."""

from copy import deepcopy

from lxml import etree

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
PROFILE = "urn:ta:bpmn:profile:0.1"


def _q(name: str) -> str:
    return f"{{{BPMN}}}{name}"


def project_structural_scopes(process: etree._Element) -> etree._Element:
    """Copy and unwrap structural scopes; leave the persisted source untouched."""
    root = deepcopy(process)
    markers = [
        n
        for n in root.iter()
        if isinstance(n.tag, str) and etree.QName(n).localname == "structuralScope"
    ]
    wrappers = []
    for marker in markers:
        extension = marker.getparent()
        scope = extension.getparent() if extension is not None else None
        if (
            marker.tag != f"{{{PROFILE}}}structuralScope"
            or (marker.text or "").strip() != "diagram-group"
            or len(marker)
            or extension is None
            or extension.tag != _q("extensionElements")
            or scope is None
            or scope.tag != _q("subProcess")
            or scope in wrappers
        ):
            raise ValueError("Invalid structuralScope declaration")
        if scope.get("triggeredByEvent", "false") not in ("false", "0") or any(
            scope.find(_q(tag)) is not None
            for tag in ("standardLoopCharacteristics", "multiInstanceLoopCharacteristics")
        ):
            raise ValueError("Structural scope must be an ordinary non-loop subprocess")
        allowed_attributes = {
            "id",
            "name",
            "triggeredByEvent",
            "isForCompensation",
            "startQuantity",
            "completionQuantity",
        }
        if (
            set(scope.attrib) - allowed_attributes
            or scope.get("isForCompensation", "false") not in ("false", "0")
            or scope.get("startQuantity", "1") != "1"
            or scope.get("completionQuantity", "1") != "1"
        ):
            raise ValueError("Structural scope cannot carry activity semantics")
        allowed_children = {
            "extensionElements",
            "documentation",
            "incoming",
            "outgoing",
            "laneSet",
            "sequenceFlow",
            "startEvent",
            "endEvent",
            "intermediateCatchEvent",
            "intermediateThrowEvent",
            "boundaryEvent",
            "task",
            "userTask",
            "serviceTask",
            "scriptTask",
            "manualTask",
            "sendTask",
            "receiveTask",
            "businessRuleTask",
            "callActivity",
            "subProcess",
            "adHocSubProcess",
            "transaction",
            "exclusiveGateway",
            "parallelGateway",
            "inclusiveGateway",
            "eventBasedGateway",
            "complexGateway",
            "dataObject",
            "dataObjectReference",
            "dataStoreReference",
            "textAnnotation",
            "association",
            "group",
        }
        if any(child.tag not in {_q(tag) for tag in allowed_children} for child in scope):
            raise ValueError("Structural scope contains unsupported activity semantics")
        extensions = scope.findall(_q("extensionElements"))
        if len(extensions) != 1 or len(extension) != 1 or marker.attrib:
            raise ValueError("Structural scope cannot discard executable extensions")
        wrappers.append(scope)
    for scope in reversed(wrappers):
        _flatten(scope)
    return root


def _flatten(scope: etree._Element) -> None:
    parent = scope.getparent()
    if parent is None or parent.tag not in {_q("process"), _q("subProcess")}:
        raise ValueError("Structural scope has unsupported parent")
    ident = scope.get("id")
    starts, ends = scope.findall(_q("startEvent")), scope.findall(_q("endEvent"))
    if not ident or len(starts) != 1 or len(ends) != 1:
        raise ValueError("Structural scope requires one start and one end")
    start, end = starts[0], ends[0]
    if any(
        n.tag not in {_q("incoming"), _q("outgoing"), _q("documentation")}
        for boundary in (start, end)
        for n in boundary
    ):
        raise ValueError("Structural scope boundaries must be plain events")
    flows = scope.findall(_q("sequenceFlow"))
    nodes = {n.get("id") for n in scope if n.get("id") and n.tag != _q("sequenceFlow")}
    if any(f.get("sourceRef") not in nodes or f.get("targetRef") not in nodes for f in flows):
        raise ValueError("Structural scope contains cross-scope flow")
    incoming = [f for f in parent.findall(_q("sequenceFlow")) if f.get("targetRef") == ident]
    outgoing = [f for f in parent.findall(_q("sequenceFlow")) if f.get("sourceRef") == ident]
    entry = [f for f in flows if f.get("sourceRef") == start.get("id")]
    leave = [f for f in flows if f.get("targetRef") == end.get("id")]
    if (
        len(incoming) != 1
        or len(outgoing) != 1
        or len(entry) != 1
        or len(leave) != 1
        or any(
            f.get("targetRef") == start.get("id") or f.get("sourceRef") == end.get("id")
            for f in flows
        )
        or entry[0] is leave[0]
    ):
        raise ValueError("Structural scope requires single entry and exit")
    if any(
        f.get("name") or f.find(_q("conditionExpression")) is not None for f in [entry[0], leave[0]]
    ):
        raise ValueError("Structural scope boundary flows cannot carry semantics")
    # Reject references across the scope boundary, including boundary event attachments.
    body_ids = {n.get("id") for n in scope.iterdescendants() if n.get("id")}
    for node in scope.getroottree().getroot().iter():
        if node is scope or scope in node.iterancestors():
            continue
        if node.get("attachedToRef") == ident:
            raise ValueError("Structural scope cannot have an attached boundary event")
        if (node.get("sourceRef") == ident and node is not outgoing[0]) or (
            node.get("targetRef") == ident and node is not incoming[0]
        ):
            raise ValueError("Structural scope has cross-scope reference")
        for attr in ("sourceRef", "targetRef", "attachedToRef"):
            if node.get(attr) in body_ids:
                raise ValueError("Structural scope has cross-scope reference")
    incoming[0].set("targetRef", entry[0].get("targetRef", ""))
    outgoing[0].set("sourceRef", leave[0].get("sourceRef", ""))
    removed = {ident, start.get("id"), end.get("id")}
    lane_parent = scope.getroottree().getroot()
    for lane in lane_parent.iter(_q("lane")):
        for ref in list(lane.findall(_q("flowNodeRef"))):
            if ref.text in removed:
                lane.remove(ref)
    for lane_set in scope.findall(_q("laneSet")):
        target_set = lane_parent.find(_q("laneSet"))
        if target_set is None:
            lane_parent.append(lane_set)
        else:
            for lane in list(lane_set):
                match = next(
                    (
                        n
                        for n in target_set
                        if n.get("name") == lane.get("name") and lane.get("name")
                    ),
                    None,
                )
                if match is None:
                    target_set.append(lane)
                else:
                    for child in list(lane):
                        match.append(child)
    excluded = {start, end, entry[0], leave[0]}
    for child in list(scope):
        if child not in excluded and child.tag not in {
            _q("extensionElements"),
            _q("laneSet"),
            _q("documentation"),
            _q("incoming"),
            _q("outgoing"),
        }:
            parent.append(child)
    parent.remove(scope)
