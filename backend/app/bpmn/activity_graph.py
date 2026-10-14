"""Reduces a BPMN process to the activity graph of Sungkono et al.

G := (Y, S) with S ⊆ Y x Y x {SEQUENCE, XOR, AND, OR}: activities are the nodes, gateways disappear
into edge labels with a SPLIT or JOIN role (JUTI 2026, §2.2-2.3). Where a gateway touches another
gateway, or both joins and splits, no single label fits, so an invisible task is inserted (GAITN,
JKSU-CIS 2023): `skip` when a split goes straight to its join, `redo` when the flow loops back, and
`stack` for the remaining non-prime cases.
"""

from dataclasses import dataclass
from functools import cached_property
from typing import Literal

from app.bpmn.model import BpmnProcess, Element, Flow, RelationType

Role = Literal["SPLIT", "JOIN", "NONE"]
InvisibleKind = Literal["skip", "redo", "stack"]


@dataclass(frozen=True)
class Activity:
    key: str
    name: str
    kind: Literal["task", "event", "invisible"]
    type: str
    bpmn_id: str | None
    lane: str | None = None
    invisible_kind: InvisibleKind | None = None
    attached_to: str | None = None
    data_inputs: tuple[str, ...] = ()
    data_outputs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Relation:
    source: str
    target: str
    type: RelationType
    role: Role
    gateway: str | None = None
    condition: str | None = None
    label: str = ""
    via: Literal["flow", "boundary"] = "flow"


@dataclass(frozen=True)
class ActivityGraph:
    activities: tuple[Activity, ...]
    relations: tuple[Relation, ...]
    warnings: tuple[str, ...] = ()

    @cached_property
    def _by_key(self) -> dict[str, Activity]:
        return {a.key: a for a in self.activities}

    def activity(self, key: str) -> Activity:
        return self._by_key[key]

    def has(self, key: str) -> bool:
        return key in self._by_key

    def successors(self, key: str) -> tuple[str, ...]:
        return tuple(r.target for r in self.relations if r.source == key and r.via == "flow")

    def predecessors(self, key: str) -> tuple[str, ...]:
        return tuple(r.source for r in self.relations if r.target == key and r.via == "flow")

    def outgoing(self, key: str) -> tuple[Relation, ...]:
        return tuple(r for r in self.relations if r.source == key and r.via == "flow")

    def incoming(self, key: str) -> tuple[Relation, ...]:
        return tuple(r for r in self.relations if r.target == key and r.via == "flow")


@dataclass(frozen=True)
class _Gateway:
    id: str  # working id; "<bpmn id>#join" / "#split" when a mixed gateway is cut in two
    bpmn_id: str
    type: RelationType


def build_activity_graph(process: BpmnProcess) -> ActivityGraph:
    return _Builder(process).build()


class _Builder:
    def __init__(self, process: BpmnProcess) -> None:
        self._process = process
        self._activities: dict[str, Activity] = {
            e.id: _activity_from(e) for e in process.elements if e.kind != "gateway"
        }
        self._gateways: dict[str, _Gateway] = {
            e.id: _Gateway(e.id, e.id, e.gateway_type or "XOR")
            for e in process.elements
            if e.kind == "gateway"
        }
        self._edges: list[Flow] = list(process.flows)
        self._warnings: list[str] = []

    def build(self) -> ActivityGraph:
        back_edges = _back_edges(self._process)
        self._cut_mixed_gateways()
        self._separate_adjacent_gateways(back_edges)
        relations = (
            self._direct_relations() + self._gateway_relations() + self._boundary_relations()
        )
        return ActivityGraph(
            activities=tuple(self._activities.values()),
            relations=tuple(relations),
            warnings=tuple(self._warnings),
        )

    def _ins(self, node: str) -> list[Flow]:
        return [e for e in self._edges if e.target == node]

    def _outs(self, node: str) -> list[Flow]:
        return [e for e in self._edges if e.source == node]

    def _cut_mixed_gateways(self) -> None:
        for gateway in list(self._gateways.values()):
            if len(self._ins(gateway.id)) < 2 or len(self._outs(gateway.id)) < 2:
                continue
            join_id, split_id, tau = (
                f"{gateway.id}#join",
                f"{gateway.id}#split",
                f"tau:{gateway.id}",
            )
            self._gateways[join_id] = _Gateway(join_id, gateway.bpmn_id, gateway.type)
            self._gateways[split_id] = _Gateway(split_id, gateway.bpmn_id, gateway.type)
            del self._gateways[gateway.id]
            self._activities[tau] = _invisible(tau, "stack")
            self._edges = [
                _retarget(e, join_id)
                if e.target == gateway.id
                else _resource(e, split_id)
                if e.source == gateway.id
                else e
                for e in self._edges
            ] + [Flow(f"{tau}:in", join_id, tau), Flow(f"{tau}:out", tau, split_id)]

    def _separate_adjacent_gateways(self, back_edges: set[str]) -> None:
        separated: list[Flow] = []
        for edge in self._edges:
            source, target = self._gateways.get(edge.source), self._gateways.get(edge.target)
            if source is None or target is None:
                separated.append(edge)
                continue
            tau = f"tau:{source.bpmn_id}>{target.bpmn_id}"
            self._activities[tau] = _invisible(
                tau, self._invisible_kind(edge, source, target, back_edges)
            )
            separated += [
                Flow(edge.id, edge.source, tau, edge.name, edge.condition),
                Flow(f"{tau}:out", tau, edge.target),
            ]
        self._edges = separated

    def _invisible_kind(
        self, edge: Flow, source: _Gateway, target: _Gateway, back_edges: set[str]
    ) -> InvisibleKind:
        if edge.id in back_edges:
            return "redo"
        is_split = len(self._outs(source.id)) > 1
        is_join = len(self._ins(target.id)) > 1
        return "skip" if is_split and is_join and source.type == target.type else "stack"

    def _direct_relations(self) -> list[Relation]:
        return [
            Relation(e.source, e.target, "SEQUENCE", "NONE", label=e.name, condition=e.condition)
            for e in self._edges
            if e.source in self._activities and e.target in self._activities
        ]

    def _gateway_relations(self) -> list[Relation]:
        relations: list[Relation] = []
        for gateway in self._gateways.values():
            ins, outs = self._ins(gateway.id), self._outs(gateway.id)
            if not ins or not outs:
                self._warnings.append(
                    f"Gateway '{gateway.bpmn_id}' has no incoming or no outgoing flow."
                )
                continue
            if len(outs) > 1:
                (entry,) = ins
                relations += [
                    Relation(
                        entry.source,
                        out.target,
                        gateway.type,
                        "SPLIT",
                        gateway.bpmn_id,
                        out.condition,
                        out.name,
                    )
                    for out in outs
                ]
            elif len(ins) > 1:
                (exit_,) = outs
                relations += [
                    Relation(
                        inc.source,
                        exit_.target,
                        gateway.type,
                        "JOIN",
                        gateway.bpmn_id,
                        label=inc.name,
                    )
                    for inc in ins
                ]
            else:
                # A gateway with one way in and one way out routes nothing: plain sequence.
                relations.append(
                    Relation(ins[0].source, outs[0].target, "SEQUENCE", "NONE", gateway.bpmn_id)
                )
        return relations

    def _boundary_relations(self) -> list[Relation]:
        return [
            Relation(a.attached_to, a.key, "XOR", "SPLIT", via="boundary")
            for a in self._activities.values()
            if a.attached_to and a.attached_to in self._activities
        ]


def _activity_from(element: Element) -> Activity:
    return Activity(
        key=element.id,
        name=element.name,
        kind="task" if element.kind == "task" else "event",
        type=element.type,
        bpmn_id=element.id,
        lane=element.lane,
        attached_to=element.attached_to,
        data_inputs=element.data_inputs,
        data_outputs=element.data_outputs,
    )


def _invisible(key: str, kind: InvisibleKind) -> Activity:
    return Activity(
        key=key, name="", kind="invisible", type="invisible", bpmn_id=None, invisible_kind=kind
    )


def _retarget(edge: Flow, target: str) -> Flow:
    return Flow(edge.id, edge.source, target, edge.name, edge.condition)


def _resource(edge: Flow, source: str) -> Flow:
    return Flow(edge.id, source, edge.target, edge.name, edge.condition)


def _back_edges(process: BpmnProcess) -> set[str]:
    """Flows that close a cycle, found by depth-first search from the start events.

    Visiting order follows document order, so the result is deterministic.
    """
    order = [e.id for e in process.elements]
    starts = [e.id for e in process.elements if e.type == "startEvent"]
    state: dict[str, str] = {}  # "open" while on the DFS stack, "done" afterwards
    back: set[str] = set()

    for root in starts + order:
        if root in state:
            continue
        stack: list[tuple[str, int]] = [(root, 0)]
        state[root] = "open"
        while stack:
            node, index = stack[-1]
            outs = process.outgoing(node)
            if index == len(outs):
                state[node] = "done"
                stack.pop()
                continue
            stack[-1] = (node, index + 1)
            flow = outs[index]
            if state.get(flow.target) == "open":
                back.add(flow.id)
            elif flow.target not in state:
                state[flow.target] = "open"
                stack.append((flow.target, 0))
    return back
