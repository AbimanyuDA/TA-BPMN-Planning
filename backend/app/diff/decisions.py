"""Decisions that appear or disappear, compared by gateway id.

Relation changes are computed between steps present in both versions, so a decision that sits
behind a new step ("Periksa sisa cuti" -> <Sisa cuti cukup?>) leaves no relation change at all:
its question, conditions and default would never reach the planner. Here every exclusive or
inclusive split is compared by its BPMN id, which the profile keeps stable (ID-02).

When the step in front of the decision is new (or gone), nothing else describes it, so it becomes
ADD_DECISION / REMOVE_DECISION, explaining the relation changes on its gateway and on the join
that closes it. When that step exists in both versions, the ADD_BRANCH / REMOVE_BRANCH composites
already describe the decision (and experiment E1 counts them), so they only receive the whole
decision in their details. Either way, steps on its branches keep their own change and checklist;
their summary says which branch they start.
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.bpmn.activity_graph import ActivityGraph, Relation
from app.bpmn.model import BpmnProcess, Element
from app.diff.changes import Change
from app.diff.describe import label
from app.diff.matcher import Matching, normalise

DECISION_TYPES = ("XOR", "OR")
RELATION_TYPES = frozenset(
    {"RELATION_TYPE_CHANGED", "SUCCESSOR_ADDED", "SUCCESSOR_REMOVED", "CONDITION_CHANGED"}
)
BRANCH_COMPOSITES = frozenset({"ADD_BRANCH", "REMOVE_BRANCH"})


@dataclass(frozen=True)
class _Decision:
    gateway: Element
    source: str  # activity key in front of the gateway
    source_name: str
    branches: tuple[dict[str, object], ...]
    joins: frozenset[str]  # gateway ids of the join that closes it


def with_decisions(
    changes: list[Change],
    old_process: BpmnProcess,
    new_process: BpmnProcess,
    old: ActivityGraph,
    new: ActivityGraph,
    matching: Matching,
) -> list[Change]:
    old_splits, new_splits = _splits(old_process), _splits(new_process)
    added = [
        _decision(g, new, new_process, old_process)
        for g in new_splits.values()
        if g.id not in old_splits
        and not _same_question(g, old_splits)
        and not _counterpart(g, new, old, matching.old_for)
    ]
    removed = [
        _decision(g, old, old_process, new_process)
        for g in old_splits.values()
        if g.id not in new_splits
        and not _same_question(g, new_splits)
        and not _counterpart(g, old, new, matching.new_for)
    ]
    result = list(changes)
    for decision in filter(None, added):
        if matching.old_for(decision.source) is None:
            result = _fold(result, decision, _added(decision, new, matching))
        else:
            result = _describe_branches(result, decision, "ADD_BRANCH")
        result = _mark_branches(result, decision, "ACTIVITY_ADDED", "new_key", "on")
    for decision in filter(None, removed):
        if matching.new_for(decision.source) is None:
            result = _fold(result, decision, _removed(decision, old, matching))
        else:
            result = _describe_branches(result, decision, "REMOVE_BRANCH")
        result = _mark_branches(result, decision, "ACTIVITY_REMOVED", "old_key", "from")
    return result


def _same_question(gateway: Element, others: dict[str, Element]) -> bool:
    """A split asking the same question, of the same type: the steps around it may have been
    reworded beyond what the matcher pairs, but the decision is the one that was there."""
    question = normalise(gateway.name)
    return bool(question) and any(
        normalise(o.name) == question and o.gateway_type == gateway.gateway_type
        for o in others.values()
    )


def _counterpart(
    gateway: Element,
    graph: ActivityGraph,
    other: ActivityGraph,
    counterpart: Callable[[str], str | None],
) -> bool:
    """Whether the other version has the same decision under another id: a redrawn diagram gives
    gateways new ids, and a task moved in front of a decision takes the decision along. Same means
    a split of the same type from the same step, or one leading to the same steps.
    """
    splits = [r for r in graph.relations if _base(r.gateway) == gateway.id and r.role == "SPLIT"]
    same_type = [r for r in other.relations if (r.role, r.type) == ("SPLIT", gateway.gateway_type)]
    sources = {counterpart(r.source) for r in splits} - {None}
    if any(r.source in sources for r in same_type):
        return True
    targets = {counterpart(r.target) for r in splits}
    if None in targets:
        return False
    by_gateway: dict[str, set[str]] = {}
    for r in same_type:
        by_gateway.setdefault(_base(r.gateway), set()).add(r.target)
    return targets in by_gateway.values()


def _splits(process: BpmnProcess) -> dict[str, Element]:
    outgoing: dict[str, int] = {}
    for flow in process.flows:
        outgoing[flow.source] = outgoing.get(flow.source, 0) + 1
    return {
        e.id: e
        for e in process.elements
        if e.kind == "gateway" and e.gateway_type in DECISION_TYPES and outgoing.get(e.id, 0) > 1
    }


def _base(gateway_id: str | None) -> str:
    return (gateway_id or "").split("#")[0]


def _decision(
    gateway: Element, graph: ActivityGraph, process: BpmnProcess, other: BpmnProcess
) -> _Decision | None:
    splits = [r for r in graph.relations if _base(r.gateway) == gateway.id and r.role == "SPLIT"]
    if not splits:
        return None
    default_target = next((f.target for f in process.flows if f.id == gateway.default_flow), None)
    branches = sorted(
        (
            {**_branch(r, default_target), "to_name": label(graph, r.target).strip('"')}
            for r in splits
        ),
        key=lambda b: (bool(b["default"]), str(b["label"] or ""), str(b["to"])),
    )
    source = sorted(r.source for r in splits)[0]
    return _Decision(
        gateway=gateway,
        source=source,
        source_name=label(graph, source).strip('"'),
        branches=tuple(branches),
        joins=_joins(gateway, graph, process, other, source),
    )


def _branch(relation: Relation, default_target: str | None) -> dict[str, object]:
    # The default flow carries no condition (DEC-01); when the gateway names one, the branch
    # without a condition is it.
    return {
        "to": relation.target,
        "label": relation.label or None,
        "condition": relation.condition,
        "default": relation.condition is None and default_target is not None,
    }


def _joins(
    gateway: Element, graph: ActivityGraph, process: BpmnProcess, other: BpmnProcess, source: str
) -> frozenset[str]:
    """Joins of the same type that exist only in this version and are reached from the decision."""
    known = {e.id for e in other.elements}
    reachable = _reachable(graph, source)
    joins = set()
    for element in process.elements:
        if element.kind != "gateway" or element.gateway_type != gateway.gateway_type:
            continue
        if element.id in known or element.id == gateway.id:
            continue
        sources = {
            r.source for r in graph.relations if _base(r.gateway) == element.id and r.role == "JOIN"
        }
        if sources and sources <= reachable:
            joins.add(element.id)
    return frozenset(joins)


def _reachable(graph: ActivityGraph, start: str) -> set[str]:
    seen, queue = {start}, deque([start])
    while queue:
        for nxt in graph.successors(queue.popleft()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def _name(decision: _Decision) -> str:
    return f'"{decision.gateway.name}"' if decision.gateway.name else "a decision"


def _titled(decision: _Decision) -> str:
    """The name after the word "decision", or nothing for an unnamed gateway."""
    return f' "{decision.gateway.name}"' if decision.gateway.name else ""


def _branch_text(branch: dict[str, object], graph: ActivityGraph) -> str:
    name = f'"{branch["label"]}" ' if branch["label"] else ""
    target = label(graph, str(branch["to"]))
    if branch["default"]:
        return f"otherwise {name}goes to {target}"
    if branch["condition"]:
        return f"{name}when {branch['condition']} goes to {target}"
    return f"{name}goes to {target}"


def _details(decision: _Decision) -> dict[str, object]:
    return {
        "gateway": decision.gateway.id,
        "name": decision.gateway.name,
        "type": decision.gateway.gateway_type,
        "after": decision.source,
        "after_name": decision.source_name,
        "branches": [dict(b) for b in decision.branches],
        **({"notes": list(decision.gateway.notes)} if decision.gateway.notes else {}),
    }


def _added(decision: _Decision, graph: ActivityGraph, matching: Matching) -> Change:
    branches = "; ".join(_branch_text(b, graph) for b in decision.branches)
    return Change(
        id=f"ADD_DECISION:{decision.gateway.id}",
        type="ADD_DECISION",
        category="composite",
        summary=f"New decision{_titled(decision)} after {label(graph, decision.source)}: "
        f"{branches}.",
        old_key=matching.old_for(decision.source),
        new_key=decision.source,
        details=_details(decision),
    )


def _removed(decision: _Decision, graph: ActivityGraph, matching: Matching) -> Change:
    branches = "; ".join(_branch_text(b, graph) for b in decision.branches)
    return Change(
        id=f"REMOVE_DECISION:{decision.gateway.id}",
        type="REMOVE_DECISION",
        category="composite",
        summary=f"Removed the decision{_titled(decision)} after {label(graph, decision.source)}. "
        f"It chose: {branches}.",
        old_key=decision.source,
        new_key=matching.new_for(decision.source),
        details=_details(decision),
    )


def _fold(changes: list[Change], decision: _Decision, composite: Change) -> list[Change]:
    gateways = {decision.gateway.id, *decision.joins}
    relation_ids = {
        c.id
        for c in changes
        if c.type in RELATION_TYPES and _base(str(c.details.get("gateway") or "")) in gateways
    }
    replaced = [
        c for c in changes if c.type in BRANCH_COMPOSITES and c.parts and c.parts[0] in relation_ids
    ]
    replaced_ids = {c.id for c in replaced}
    released = {p for c in replaced for p in c.parts if p not in relation_ids}
    parts = tuple(sorted(relation_ids))
    folded = replace(
        composite,
        parts=parts,
        needs_human=any(c.needs_human for c in changes if c.id in relation_ids),
    )
    result = []
    for change in changes:
        if change.id in replaced_ids:
            continue
        if change.id in relation_ids:
            change = replace(change, covered_by=folded.id)
        elif change.id in released and change.covered_by in replaced_ids:
            change = replace(change, covered_by=None)
        result.append(change)
    return [folded, *result]


def _describe_branches(
    changes: list[Change], decision: _Decision, branch_type: str
) -> list[Change]:
    """A decision put between steps that exist in both versions is already described by its
    ADD_BRANCH / REMOVE_BRANCH composites; they get the whole decision so a reader sees all of it.
    """
    relation_ids = {
        c.id
        for c in changes
        if c.type in RELATION_TYPES
        and _base(str(c.details.get("gateway") or "")) == decision.gateway.id
    }
    return [
        replace(c, details={**c.details, "decision": _details(decision)})
        if c.type == branch_type and c.parts and c.parts[0] in relation_ids
        else c
        for c in changes
    ]


def _mark_branches(
    changes: list[Change], decision: _Decision, change_type: str, key: str, word: str
) -> list[Change]:
    starts = {str(b["to"]): b for b in decision.branches}
    result = []
    for change in changes:
        branch = starts.get(getattr(change, key) or "")
        if change.type == change_type and branch is not None:
            where = f'the "{branch["label"]}" branch' if branch["label"] else "a branch"
            change = replace(
                change,
                summary=f"{change.summary.rstrip('.')} {word} {where} of {_name(decision)}.",
                details={
                    **change.details,
                    "branch": {
                        "gateway": decision.gateway.id,
                        "name": decision.gateway.name,
                        "label": branch["label"],
                    },
                },
            )
        result.append(change)
    return result
