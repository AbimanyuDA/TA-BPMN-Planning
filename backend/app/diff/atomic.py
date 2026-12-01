"""Atomic changes between two activity graphs.

Adapts Algorithm 1 of Sungkono et al. (2026): there, the relation types of common activities are
compared to merge two variants; here the same comparison, on the activities the matcher paired,
says what changed between an old and a new version.
"""

from dataclasses import replace

from app.bpmn.activity_graph import Activity, ActivityGraph, Relation
from app.bpmn.model import BpmnProcess
from app.diff.changes import Change
from app.diff.describe import label, name_of, route, task_type, with_lane
from app.diff.matcher import Matching, normalise
from app.diff.notes import note_change


def atomic_changes(
    old: ActivityGraph,
    new: ActivityGraph,
    old_process: BpmnProcess,
    new_process: BpmnProcess,
    matching: Matching,
    review_gateways: frozenset[str],
) -> list[Change]:
    ambiguous_old = {a.old_key for a in matching.ambiguous}
    ambiguous_new = {a.new_key for a in matching.ambiguous}
    changes: list[Change] = []
    changes += [_added(new.activity(k), k in ambiguous_new) for k in matching.unmatched_new]
    changes += [_removed(old.activity(k), k in ambiguous_old) for k in matching.unmatched_old]
    for pair in matching.pairs:
        before, after = old.activity(pair.old_key), new.activity(pair.new_key)
        if before.kind != "invisible":
            changes += _node_changes(before, after)
        changes += _relation_changes(old, new, before, after, matching, review_gateways)
        changes += _boundary_changes(old, new, before, after, matching)
    changes += _lane_changes(old, new)
    changes += _message_changes(old_process, new_process, matching)
    return [_with_contracts(change, old, new) for change in changes]


def _with_contracts(change: Change, old: ActivityGraph, new: ActivityGraph) -> Change:
    """Keep task contracts on structural changes as well as metadata-only changes."""
    keys = {change.old_key, change.new_key}
    keys.update(
        v for k, v in change.details.items() if k in ("target", "target_old") and isinstance(v, str)
    )
    contracts = {}
    for version, graph in (("baseline", old), ("draft", new)):
        contracts[version] = {
            a.key: a.semantic_contract.model_dump()
            for a in graph.activities
            if a.key in keys and a.semantic_contract is not None
        }
    if any(contracts.values()):
        return replace(change, details={**change.details, "semantic_contracts": contracts})
    return change


def _added(activity: Activity, ambiguous: bool) -> Change:
    return Change(
        id=f"ACTIVITY_ADDED:{activity.key}",
        type="ACTIVITY_ADDED",
        category="node",
        summary=f"Added {with_lane(activity)}.",
        new_key=activity.key,
        details=_node_details(activity),
        needs_human=ambiguous,
    )


def _removed(activity: Activity, ambiguous: bool) -> Change:
    return Change(
        id=f"ACTIVITY_REMOVED:{activity.key}",
        type="ACTIVITY_REMOVED",
        category="node",
        summary=f"Removed {with_lane(activity)}.",
        old_key=activity.key,
        details=_node_details(activity),
        needs_human=ambiguous,
    )


def _node_details(activity: Activity) -> dict[str, object]:
    details: dict[str, object] = {
        "name": activity.name,
        "lane": activity.lane,
        "activity_type": activity.type,
    }
    return {**details, "notes": list(activity.notes)} if activity.notes else details


def _node_changes(before: Activity, after: Activity) -> list[Change]:
    suffix = f"{before.key}:{after.key}"
    changes = []
    noted = note_change(
        subject=after.key,
        on=name_of(after),
        before=before.notes,
        after=after.notes,
        old_key=before.key,
        new_key=after.key,
        element=after.key,
    )
    if noted:
        changes.append(noted)
    if normalise(before.name) != normalise(after.name):
        changes.append(
            Change(
                id=f"ACTIVITY_RENAMED:{suffix}",
                type="ACTIVITY_RENAMED",
                category="node",
                summary=f"Renamed {name_of(before)} to {name_of(after)}.",
                details={"from": before.name, "to": after.name, "activity_type": after.type},
                old_key=before.key,
                new_key=after.key,
            )
        )
    if before.semantic_contract != after.semantic_contract:
        changes.append(
            Change(
                id=f"SEMANTIC_CONTRACT_CHANGED:{suffix}",
                type="SEMANTIC_CONTRACT_CHANGED",
                category="data",
                summary=f"Business contract changed for {name_of(after)}.",
                old_key=before.key,
                new_key=after.key,
                details={
                    "from": before.semantic_contract.model_dump()
                    if before.semantic_contract
                    else None,
                    "to": after.semantic_contract.model_dump() if after.semantic_contract else None,
                },
            )
        )
    if before.type != after.type and before.kind == after.kind == "task":
        changes.append(
            Change(
                id=f"TASK_TYPE_CHANGED:{suffix}",
                type="TASK_TYPE_CHANGED",
                category="node",
                summary=f"{name_of(after)} changed from a {task_type(before.type)} "
                f"to a {task_type(after.type)}.",
                details={"from": before.type, "to": after.type},
                old_key=before.key,
                new_key=after.key,
            )
        )
    if before.lane != after.lane:
        changes.append(
            Change(
                id=f"ACTOR_CHANGED:{suffix}",
                type="ACTOR_CHANGED",
                category="actor",
                summary=f"{name_of(after)} moved from {before.lane or 'no lane'} "
                f"to {after.lane or 'no lane'}.",
                details={"from": before.lane, "to": after.lane, "activity_type": after.type},
                old_key=before.key,
                new_key=after.key,
            )
        )
    if (set(before.data_inputs), set(before.data_outputs)) != (
        set(after.data_inputs),
        set(after.data_outputs),
    ):
        changes.append(
            Change(
                id=f"DATA_IO_CHANGED:{suffix}",
                type="DATA_IO_CHANGED",
                category="data",
                summary=f"{name_of(after)} now works with different data.",
                details={
                    "reads_added": sorted(set(after.data_inputs) - set(before.data_inputs)),
                    "reads_removed": sorted(set(before.data_inputs) - set(after.data_inputs)),
                    "writes_added": sorted(set(after.data_outputs) - set(before.data_outputs)),
                    "writes_removed": sorted(set(before.data_outputs) - set(after.data_outputs)),
                },
                old_key=before.key,
                new_key=after.key,
            )
        )
    return changes


def _relation_changes(
    old: ActivityGraph,
    new: ActivityGraph,
    before: Activity,
    after: Activity,
    matching: Matching,
    review_gateways: frozenset[str],
) -> list[Change]:
    old_out = {_in_new(matching, r.target): r for r in old.outgoing(before.key)}
    new_out = {r.target: r for r in new.outgoing(after.key)}
    source = label(new, after.key)
    changes = []

    for target in sorted(old_out.keys() & new_out.keys()):
        was, now = old_out[target], new_out[target]
        flagged = bool({was.gateway, now.gateway} & review_gateways)
        if (was.type, was.role) != (now.type, now.role):
            changes.append(
                Change(
                    id=f"RELATION_TYPE_CHANGED:{after.key}>{target}",
                    type="RELATION_TYPE_CHANGED",
                    category="relation",
                    summary=f"After {source}, {label(new, target)} is now reached {route(now)} "
                    f"instead of {route(was)}.",
                    details=_relation_details(now, target, was),
                    needs_human=flagged,
                    old_key=before.key,
                    new_key=after.key,
                )
            )
        if (was.condition or "") != (now.condition or ""):
            changes.append(
                Change(
                    id=f"CONDITION_CHANGED:{after.key}>{target}",
                    type="CONDITION_CHANGED",
                    category="relation",
                    summary=f"The condition for going from {source} to "
                    f"{label(new, target)} changed.",
                    details={
                        "target": target,
                        "gateway": now.gateway,
                        "from": was.condition,
                        "to": now.condition,
                    },
                    needs_human=flagged,
                    old_key=before.key,
                    new_key=after.key,
                )
            )
    for target in sorted(new_out.keys() - old_out.keys()):
        relation = new_out[target]
        changes.append(
            Change(
                id=f"SUCCESSOR_ADDED:{after.key}>{target}",
                type="SUCCESSOR_ADDED",
                category="relation",
                summary=f"{source} now leads to {label(new, target)} {route(relation)}.",
                details=_relation_details(relation, target),
                needs_human=relation.gateway in review_gateways,
                old_key=before.key,
                new_key=after.key,
            )
        )
    for target in sorted(old_out.keys() - new_out.keys()):
        relation = old_out[target]
        changes.append(
            Change(
                id=f"SUCCESSOR_REMOVED:{before.key}>{relation.target}",
                type="SUCCESSOR_REMOVED",
                category="relation",
                summary=f"{source} no longer leads to {label(old, relation.target)}.",
                details={**_relation_details(relation, None), "target_old": relation.target},
                old_key=before.key,
                new_key=after.key,
            )
        )
    return changes


def _relation_details(
    now: Relation, target: str | None, was: Relation | None = None
) -> dict[str, object]:
    details: dict[str, object] = {
        "target": target,
        "type": now.type,
        "role": now.role,
        "gateway": now.gateway,
        "label": now.label,
        "condition": now.condition,
    }
    if was is not None:
        details |= {
            "from_type": was.type,
            "from_role": was.role,
            "to_type": now.type,
            "to_role": now.role,
        }
    return details


def _boundary_changes(
    old: ActivityGraph, new: ActivityGraph, before: Activity, after: Activity, matching: Matching
) -> list[Change]:
    old_events = {
        _in_new(matching, r.target)
        for r in old.relations
        if r.via == "boundary" and r.source == before.key
    }
    new_events = {r.target for r in new.relations if r.via == "boundary" and r.source == after.key}
    changes = []
    for event in sorted(new_events - old_events):
        changes.append(
            Change(
                id=f"EXCEPTION_PATH_ADDED:{after.key}>{event}",
                type="EXCEPTION_PATH_ADDED",
                category="relation",
                summary=f"{name_of(after)} can now be interrupted by {label(new, event)}.",
                old_key=before.key,
                new_key=after.key,
                details={"event": event, "event_name": new.activity(event).name},
            )
        )
    for event in sorted(old_events - new_events):
        old_event = event.removeprefix("old:")
        changes.append(
            Change(
                id=f"EXCEPTION_PATH_REMOVED:{before.key}>{old_event}",
                type="EXCEPTION_PATH_REMOVED",
                category="relation",
                summary=f"{name_of(after)} can no longer be interrupted by "
                f"{label(old, old_event)}.",
                old_key=before.key,
                new_key=after.key,
                details={"event_old": old_event},
            )
        )
    return changes


def _lane_changes(old: ActivityGraph, new: ActivityGraph) -> list[Change]:
    old_lanes = {a.lane for a in old.activities if a.lane}
    new_lanes = {a.lane for a in new.activities if a.lane}
    added = [
        Change(
            id=f"LANE_ADDED:{lane}",
            type="LANE_ADDED",
            category="actor",
            summary=f'New lane "{lane}".',
            details={"lane": lane},
        )
        for lane in sorted(new_lanes - old_lanes)
    ]
    removed = [
        Change(
            id=f"LANE_REMOVED:{lane}",
            type="LANE_REMOVED",
            category="actor",
            summary=f'Lane "{lane}" was removed.',
            details={"lane": lane},
        )
        for lane in sorted(old_lanes - new_lanes)
    ]
    return added + removed


def _message_changes(old: BpmnProcess, new: BpmnProcess, matching: Matching) -> list[Change]:
    def keyed(process: BpmnProcess, in_old: bool) -> dict[tuple[str, str, str], str]:
        result = {}
        for flow in process.message_flows:
            source = _in_new(matching, flow.source) if in_old else flow.source
            target = _in_new(matching, flow.target) if in_old else flow.target
            result[(flow.name, source.removeprefix("old:"), target.removeprefix("old:"))] = flow.id
        return result

    before, after = keyed(old, True), keyed(new, False)
    changes = []
    for key in sorted(after.keys() - before.keys()):
        changes.append(_message(key, "added", after[key]))
    for key in sorted(before.keys() - after.keys()):
        changes.append(_message(key, "removed", before[key]))
    return changes


def _message(key: tuple[str, str, str], kind: str, flow_id: str) -> Change:
    name, source, target = key
    return Change(
        id=f"MESSAGE_FLOW_CHANGED:{kind}:{flow_id}",
        type="MESSAGE_FLOW_CHANGED",
        category="data",
        summary=f'Message "{name or flow_id}" was {kind}.',
        details={"change": kind, "name": name, "source": source, "target": target},
    )


def _in_new(matching: Matching, old_key: str) -> str:
    """The key an old activity has in the new graph, or a marker that it has none."""
    return matching.new_for(old_key) or f"old:{old_key}"
