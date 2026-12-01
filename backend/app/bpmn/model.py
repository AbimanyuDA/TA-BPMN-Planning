from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal

from app.bpmn.contracts import ActionContract

ElementKind = Literal["task", "event", "gateway"]
RelationType = Literal["SEQUENCE", "XOR", "AND", "OR"]


@dataclass(frozen=True)
class Element:
    """A flow node exactly as the BPMN file describes it (before any graph reduction)."""

    id: str
    kind: ElementKind
    type: str  # BPMN tag: userTask, exclusiveGateway, boundaryEvent, ...
    name: str
    lane: str | None = None
    gateway_type: RelationType | None = None
    default_flow: str | None = None
    attached_to: str | None = None
    subprocess: str | None = None
    data_inputs: tuple[str, ...] = ()
    data_outputs: tuple[str, ...] = ()
    semantic_contract: ActionContract | None = None
    notes: tuple[str, ...] = ()  # text annotations joined to this element (app.bpmn.notes)
    called_element: str | None = None  # callActivity: id of the process it runs


@dataclass(frozen=True)
class Flow:
    id: str
    source: str
    target: str
    name: str = ""
    condition: str | None = None


@dataclass(frozen=True)
class MessageFlow:
    id: str
    name: str
    source: str
    target: str


@dataclass(frozen=True)
class BpmnProcess:
    id: str
    name: str
    participant: str | None
    elements: tuple[Element, ...]
    flows: tuple[Flow, ...]
    message_flows: tuple[MessageFlow, ...] = ()
    notes: tuple[str, ...] = ()  # notes on the process, its flows and lanes, or joined to nothing

    @cached_property
    def _by_id(self) -> dict[str, Element]:
        return {element.id: element for element in self.elements}

    @cached_property
    def _outgoing(self) -> dict[str, tuple[Flow, ...]]:
        return _group(self.flows, by_source=True)

    @cached_property
    def _incoming(self) -> dict[str, tuple[Flow, ...]]:
        return _group(self.flows, by_source=False)

    def element(self, element_id: str) -> Element:
        return self._by_id[element_id]

    def has(self, element_id: str) -> bool:
        return element_id in self._by_id

    def outgoing(self, element_id: str) -> tuple[Flow, ...]:
        return self._outgoing.get(element_id, ())

    def incoming(self, element_id: str) -> tuple[Flow, ...]:
        return self._incoming.get(element_id, ())

    @property
    def display_name(self) -> str:
        return self.participant or self.name or self.id


@dataclass(frozen=True)
class BpmnDocument:
    processes: tuple[BpmnProcess, ...]
    warnings: tuple[str, ...] = field(default=())

    def process(self, process_id: str) -> BpmnProcess | None:
        return next((p for p in self.processes if p.id == process_id), None)


def _group(flows: tuple[Flow, ...], *, by_source: bool) -> dict[str, tuple[Flow, ...]]:
    grouped: dict[str, list[Flow]] = {}
    for flow in flows:
        key = flow.source if by_source else flow.target
        grouped.setdefault(key, []).append(flow)
    return {key: tuple(items) for key, items in grouped.items()}
