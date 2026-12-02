"""The invisible non-prime tasks (τ) a process has, as people read them.

The activity graph labels every τ with its stack (bpmn/activity_graph.py); this module turns those
labels back into BPMN terms: the gateways a stack is made of, the flows each τ sits on, the
branches of each block, and what the code has to keep true for it. The last part is the checklist
the planner gets when such a stack is formed (rules/templates.py), so the τ panel and the planner
never disagree. The stacks are the ones stack changes compare (diff/stack_changes.py).
"""

from typing import Literal

from pydantic import BaseModel

from app.bpmn.activity_graph import (
    ActivityGraph,
    GatewayPair,
    Stack,
    StackKind,
    build_activity_graph,
)
from app.bpmn.model import BpmnProcess
from app.diff.stack_changes import StackUnit, formed_change, stack_units
from app.rules.templates import checklist_for

Handling = Literal["full", "generic"]
Block = Literal["parallel", "chosen"]


class StackGateway(BaseModel):
    id: str
    name: str
    type: str  # XOR, AND or OR


class StackTau(BaseModel):
    """One invisible task: the two gateways it stands between and the BPMN flows joining them."""

    key: str
    side: Literal["SPLIT", "JOIN"]
    source: str
    target: str
    flows: list[str]


class StackBranch(BaseModel):
    id: str
    name: str
    block: Block  # parallel: every case runs it; chosen: a case picks it


class Obligation(BaseModel):
    id: str
    layer: str
    text: str


class StackInfo(BaseModel):
    id: str  # the id stack changes use for the same stack
    kind: StackKind
    outer: StackGateway
    inner: list[StackGateway]
    joins: list[StackGateway]
    taus: list[StackTau]
    branches: list[StackBranch]
    system_block: bool
    parent: str | None  # the stack this one sits in
    obligations: list[Obligation]


class StackOverview(BaseModel):
    handling: Handling
    stacks: list[StackInfo]
    taus: int  # invisible non-prime tasks, SPLIT and JOIN side
    counts: dict[str, int]  # stacks per kind


def stack_overview(process: BpmnProcess, handling: Handling = "full") -> StackOverview:
    """With the ablation ("generic") no τ has a stack kind, so there is nothing to show."""
    if handling == "generic":
        return StackOverview(handling=handling, stacks=[], taus=0, counts={})
    graph = build_activity_graph(process)
    units = stack_units(graph)
    unit_of = {tau: unit.id for unit in units for tau in unit.taus}
    stacks = [_info(process, graph, unit, unit_of) for unit in units]
    counts: dict[str, int] = {}
    for stack in stacks:
        counts[stack.kind] = counts.get(stack.kind, 0) + 1
    return StackOverview(
        handling=handling,
        stacks=stacks,
        taus=sum(1 for a in graph.activities if a.stack is not None),
        counts=counts,
    )


def _info(
    process: BpmnProcess, graph: ActivityGraph, unit: StackUnit, unit_of: dict[str, str]
) -> StackInfo:
    split_taus = list(unit.taus)
    partners = [p for t in split_taus if (p := _stack(graph, t).partner) is not None]
    taus = [_tau(process, graph, t) for t in split_taus + partners]
    inner = [
        _gateway(process, t.target, _pair(graph, t.key).target_type)
        for t in taus
        if t.side == "SPLIT"
    ]
    joins: list[StackGateway] = []
    for t in taus:
        if t.side != "JOIN":
            continue
        pair = _pair(graph, t.key)
        for gateway in (
            _gateway(process, pair.source, pair.source_type),
            _gateway(process, pair.target, pair.target_type),
        ):
            if gateway.id not in {j.id for j in joins}:
                joins.append(gateway)
    parent = _stack(graph, split_taus[0]).parent
    formed = formed_change(graph, unit)
    return StackInfo(
        id=unit.id,
        kind=unit.kind,
        outer=_gateway(process, unit.outer, "XOR"),
        inner=inner,
        joins=joins,
        taus=taus,
        branches=_branches(graph, split_taus),
        system_block=bool(formed.details.get("system_block")),
        parent=unit_of.get(parent) if parent else None,
        obligations=[
            Obligation(id=item.id, layer=item.layer, text=item.text)
            for item in checklist_for(formed)
        ],
    )


def _tau(process: BpmnProcess, graph: ActivityGraph, key: str) -> StackTau:
    pair = _pair(graph, key)
    flows = [f.id for f in process.flows if f.source == pair.source and f.target == pair.target]
    return StackTau(
        key=key, side=_stack(graph, key).side, source=pair.source, target=pair.target, flows=flows
    )


def _branches(graph: ActivityGraph, split_taus: list[str]) -> list[StackBranch]:
    branches = []
    for tau in split_taus:
        block: Block = "parallel" if _pair(graph, tau).target_type == "AND" else "chosen"
        for key in graph.successors(tau):
            activity = graph.activity(key)
            branches.append(
                StackBranch(id=activity.bpmn_id or key, name=activity.name or key, block=block)
            )
    return branches


def _gateway(process: BpmnProcess, gateway_id: str, type_: str) -> StackGateway:
    """Gateways BPMN leaves implicit (several flows out of a task) have no element of their own."""
    name = process.element(gateway_id).name if process.has(gateway_id) else ""
    return StackGateway(id=gateway_id, name=name, type=type_)


def _stack(graph: ActivityGraph, key: str) -> Stack:
    stack = graph.activity(key).stack
    assert stack is not None
    return stack


def _pair(graph: ActivityGraph, key: str) -> GatewayPair:
    pair = graph.activity(key).pair
    assert pair is not None
    return pair
