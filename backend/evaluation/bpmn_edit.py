"""Edits a BPMN 2.0 document the way a modeller would, to build evaluation scenarios.

Each method changes the semantic model only; diagram (DI) shapes are left out, since the diff
reads the process, not the drawing. The edits keep `incoming`/`outgoing` and lane references
consistent, so the result is a valid process.
"""

import hashlib
import itertools
from copy import deepcopy

from lxml import etree

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
_REF_ATTRS = ("sourceRef", "targetRef", "default", "attachedToRef", "processRef")
_REF_TEXT = ("incoming", "outgoing", "flowNodeRef")


def _q(tag: str) -> str:
    return f"{{{BPMN}}}{tag}"


def _attr(element: etree._Element, name: str) -> str:
    value = element.get(name)
    if value is None:
        raise ValueError(f"{element.tag!r} has no {name}")
    return value


def _detach_element(element: etree._Element) -> None:
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


class BpmnEdit:
    def __init__(self, xml: bytes | str, process_id: str) -> None:
        raw = xml.encode() if isinstance(xml, str) else xml
        self._tree = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
        found = self._tree.find(f".//{_q('process')}[@id='{process_id}']")
        if found is None:
            raise ValueError(f"no process {process_id}")
        self._process = found
        self._ids = itertools.count(1)

    def xml(self) -> bytes:
        return etree.tostring(self._tree, xml_declaration=True, encoding="UTF-8")

    def copy(self) -> "BpmnEdit":
        clone = BpmnEdit.__new__(BpmnEdit)
        clone._tree = deepcopy(self._tree)
        found = clone._tree.find(f".//{_q('process')}[@id='{self._process.get('id')}']")
        assert found is not None
        clone._process = found
        clone._ids = itertools.count(100)
        return clone

    # --- tasks --------------------------------------------------------------------------------

    def insert_between(
        self, source: str, target: str, new_id: str, name: str, tag: str = "userTask"
    ) -> "BpmnEdit":
        flow = self._flow(source, target)
        self._retarget(flow, new_id)
        self._node(tag, new_id, name, lane_of=source)
        self._add_flow(new_id, target)
        return self

    def remove(self, node_id: str) -> "BpmnEdit":
        """Removes a task with one way in and one way out, connecting its predecessor straight to
        its successor."""
        incoming = self._flows(target=node_id)
        outgoing = self._flows(source=node_id)
        if len(outgoing) != 1:
            raise ValueError(f"{node_id} must have exactly one outgoing flow")
        after = _attr(outgoing[0], "targetRef")
        for flow in incoming:
            self._retarget(flow, after)
        self._delete_flow(outgoing[0])
        self._delete_node(node_id)
        return self

    def move(self, node_id: str, before: str, after: str) -> "BpmnEdit":
        """Takes a task out of its place and puts it between `before` and `after`."""
        self._detach(node_id)
        flow = self._flow(before, after)
        self._retarget(flow, node_id)
        self._add_flow(node_id, after)
        return self

    def rename(self, node_id: str, name: str) -> "BpmnEdit":
        self._element(node_id).set("name", name)
        return self

    def change_type(self, node_id: str, tag: str) -> "BpmnEdit":
        element = self._element(node_id)
        element.tag = _q(tag)
        return self

    def move_to_lane(self, node_id: str, lane_name: str) -> "BpmnEdit":
        for ref in self._process.iter(_q("flowNodeRef")):
            if ref.text == node_id:
                _detach_element(ref)
        lane = self._process.find(f".//{_q('lane')}[@name='{lane_name}']")
        if lane is None:
            raise ValueError(f"no lane {lane_name}")
        etree.SubElement(lane, _q("flowNodeRef")).text = node_id
        return self

    # --- gateways -----------------------------------------------------------------------------

    def add_alternative(
        self, source: str, target: str, new_id: str, name: str, condition: str
    ) -> "BpmnEdit":
        """After `source`, an exclusive choice: straight on to `target` by default, or through a
        new task when `condition` holds, which then also continues to `target`."""
        gateway = self._fresh("GW-EVAL")
        flow = self._flow(source, target)
        self._retarget(flow, gateway)
        self._node("exclusiveGateway", gateway, f"{name}?", lane_of=source)
        default = self._add_flow(gateway, target, name="No")
        self._element(gateway).set("default", _attr(default, "id"))
        self._add_flow(gateway, new_id, name="Yes", condition=condition)
        self._node("userTask", new_id, name, lane_of=source)
        self._add_flow(new_id, target)
        return self

    def parallelize(self, first: str, second: str) -> "BpmnEdit":
        """Turns `first -> second` into two branches of a parallel split and join."""
        before = self._flows(target=first)
        after = self._flows(source=second)
        if len(before) != 1 or len(after) != 1:
            raise ValueError("both tasks need one way in and one way out")
        fork, join = self._fresh("GW-EVAL-FORK"), self._fresh("GW-EVAL-JOIN")
        nxt = _attr(after[0], "targetRef")
        self._delete_flow(self._flow(first, second))
        self._retarget(before[0], fork)
        self._delete_flow(after[0])
        self._node("parallelGateway", fork, "", lane_of=first)
        self._node("parallelGateway", join, "", lane_of=second)
        for task in (first, second):
            self._add_flow(fork, task)
            self._add_flow(task, join)
        self._add_flow(join, nxt)
        return self

    def set_condition(self, flow_id: str, expression: str) -> "BpmnEdit":
        flow = self._element(flow_id)
        condition = flow.find(_q("conditionExpression"))
        if condition is None:
            condition = etree.SubElement(flow, _q("conditionExpression"))
            condition.set(f"{{{XSI}}}type", "bpmn:tFormalExpression")
        condition.text = expression
        return self

    # --- ids ----------------------------------------------------------------------------------

    def regenerate_ids(self, keep: set[str] | None = None) -> dict[str, str]:
        """Gives every flow node a new random-looking id, as redrawing a diagram does. Returns
        old id -> new id, so ground truth can be translated."""
        keep = keep or set()
        renames: dict[str, str] = {}
        for element in self._process.iter():
            if not isinstance(element.tag, str) or element.tag in (_q("sequenceFlow"), _q("lane")):
                continue
            old = element.get("id")
            if (
                old is not None
                and old not in keep
                and element.tag not in (_q("process"), _q("laneSet"))
            ):
                digest = hashlib.md5(old.encode(), usedforsecurity=False).hexdigest()[:7]
                renames[old] = f"Activity_{digest}"
        for element in self._tree.iter():
            if not isinstance(element.tag, str):
                continue
            for attr in ("id", *_REF_ATTRS, "bpmnElement"):
                value = element.get(attr)
                if value is not None and value in renames:
                    element.set(attr, renames[value])
            if element.tag in {_q(t) for t in _REF_TEXT} and element.text in renames:
                element.text = renames[element.text or ""]
        return renames

    # --- helpers ------------------------------------------------------------------------------

    def _element(self, element_id: str) -> etree._Element:
        found = self._process.find(f".//*[@id='{element_id}']")
        if found is None:
            raise ValueError(f"no element {element_id}")
        return found

    def _flows(self, source: str | None = None, target: str | None = None) -> list[etree._Element]:
        return [
            f
            for f in self._process.iter(_q("sequenceFlow"))
            if (source is None or f.get("sourceRef") == source)
            and (target is None or f.get("targetRef") == target)
        ]

    def _flow(self, source: str, target: str) -> etree._Element:
        flows = self._flows(source, target)
        if len(flows) != 1:
            raise ValueError(f"expected one flow {source} -> {target}, found {len(flows)}")
        return flows[0]

    def _fresh(self, prefix: str) -> str:
        return f"{prefix}-{next(self._ids)}"

    def _node(self, tag: str, node_id: str, name: str, lane_of: str) -> None:
        element = etree.SubElement(self._process, _q(tag), id=node_id)
        if name:
            element.set("name", name)
        for flow in self._flows(target=node_id):
            etree.SubElement(element, _q("incoming")).text = flow.get("id")
        for ref in self._process.iter(_q("flowNodeRef")):
            lane = ref.getparent()
            if ref.text == lane_of and lane is not None:
                etree.SubElement(lane, _q("flowNodeRef")).text = node_id
                break

    def _add_flow(
        self, source: str, target: str, name: str = "", condition: str | None = None
    ) -> etree._Element:
        flow_id = self._fresh("FLOW-EVAL")
        flow = etree.SubElement(
            self._process, _q("sequenceFlow"), id=flow_id, sourceRef=source, targetRef=target
        )
        if name:
            flow.set("name", name)
        if condition:
            self.set_condition(flow_id, condition)
        self._link(source, "outgoing", flow_id)
        self._link(target, "incoming", flow_id)
        return flow

    def _retarget(self, flow: etree._Element, target: str) -> None:
        flow_id = _attr(flow, "id")
        self._unlink(flow.get("targetRef"), "incoming", flow_id)
        flow.set("targetRef", target)
        self._link(target, "incoming", flow_id)

    def _delete_flow(self, flow: etree._Element) -> None:
        flow_id = _attr(flow, "id")
        self._unlink(flow.get("sourceRef"), "outgoing", flow_id)
        self._unlink(flow.get("targetRef"), "incoming", flow_id)
        _detach_element(flow)

    def _delete_node(self, node_id: str) -> None:
        _detach_element(self._element(node_id))
        # A modeller deletes the messages a removed task sent or received with it.
        for message in list(self._tree.iter(_q("messageFlow"))):
            if node_id in (message.get("sourceRef"), message.get("targetRef")):
                _detach_element(message)
        for ref in list(self._process.iter(_q("flowNodeRef"))):
            if ref.text == node_id:
                _detach_element(ref)

    def _detach(self, node_id: str) -> None:
        """Takes a one-in, one-out task out of the flow, joining its neighbours."""
        incoming = self._flows(target=node_id)
        outgoing = self._flows(source=node_id)
        if len(incoming) != 1 or len(outgoing) != 1:
            raise ValueError(f"{node_id} must have one way in and one way out")
        self._retarget(incoming[0], _attr(outgoing[0], "targetRef"))
        self._delete_flow(outgoing[0])

    def _link(self, node_id: str, kind: str, flow_id: str) -> None:
        found = self._process.find(f".//*[@id='{node_id}']")
        if found is not None:
            etree.SubElement(found, _q(kind)).text = flow_id

    def _unlink(self, node_id: str | None, kind: str, flow_id: str) -> None:
        found = self._process.find(f".//*[@id='{node_id}']") if node_id else None
        if found is None:
            return
        for ref in found.findall(_q(kind)):
            if ref.text == flow_id:
                found.remove(ref)
