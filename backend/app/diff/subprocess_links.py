"""Changes that only rewire work the app does not do.

A change can touch nothing but call activities, manual tasks and events: a new choice between two
subprocesses on L0, a subprocess moved before another, the start-to-end flow of a new process
going away. The code behind a subprocess is planned in the process it calls, a manual task is done
without the app, and an event only marks a point; the BPMN says nothing about code here, so these
changes get no checklist: asking a model about them only invites invention. The change itself
stays in the diff, and the plan says where each subprocess is planned."""

from dataclasses import replace

from app.bpmn.activity_graph import ActivityGraph
from app.diff.changes import Change
from app.rules.templates import NO_CODE_TYPES


def without_subprocess_links(
    changes: list[Change], old: ActivityGraph, new: ActivityGraph
) -> list[Change]:
    kinds = {a.key: a.type for a in old.activities} | {a.key: a.type for a in new.activities}
    return [
        replace(change, checklist=())
        if change.checklist
        and (_only_pointers(change, kinds) or _lane_without_app_work(change, new))
        else change
        for change in changes
    ]


def _lane_without_app_work(change: Change, new: ActivityGraph) -> bool:
    """A new lane whose actor, in this process, only calls subprocesses, works by hand or marks
    events: the role's code belongs to the process where the actor uses the app."""
    if change.type != "LANE_ADDED":
        return False
    own = [a for a in new.activities if a.lane == change.details.get("lane")]
    return all(a.type in NO_CODE_TYPES or a.type.endswith("Event") for a in own)


def _only_pointers(change: Change, kinds: dict[str, str]) -> bool:
    keys = _keys(change)
    return bool(keys) and all(
        kinds.get(k) in NO_CODE_TYPES or kinds.get(k, "").endswith("Event") for k in keys
    )


def _keys(change: Change) -> set[str]:
    details = change.details
    found: list[object] = [change.old_key, change.new_key, details.get("to"), details.get("target")]
    decision = details.get("decision") or (details if change.type.endswith("_DECISION") else {})
    if isinstance(decision, dict):
        found.append(decision.get("after"))
        found += [b.get("to") for b in decision.get("branches", []) if isinstance(b, dict)]
    # Some changes keep other values under these names (a note's text, a list); only ids count.
    return {k for k in found if isinstance(k, str)}
