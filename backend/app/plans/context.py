"""What the planner needs to know about each change, worked out without a model.

- `blockers`: decisions only a person can make, which must be made before planning starts.
- `affected_tasks`: the baseline tasks a change touches, and their direct neighbours. A new task
  has no code yet, so its neighbours' code shows where and how to add it.
- `relevant_links`: the trace links of those tasks, confirmed ones first; rejected and stale links
  are left out.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.bpmn.activity_graph import ActivityGraph
from app.diff.changes import Change
from app.diff.differ import DiffResult
from app.diff.matcher import Matching
from app.mapping.models import LinkView

TaskRole = Literal["changed", "new", "neighbour"]


@dataclass(frozen=True)
class Blocker:
    kind: Literal["ambiguous_pair", "gateway_note"]
    id: str
    message: str


@dataclass(frozen=True)
class TaskRef:
    key: str  # baseline key when the task is in the baseline, else the new version's key
    name: str
    role: TaskRole
    in_baseline: bool


def top_level(changes: Iterable[Change]) -> list[Change]:
    """Composites and the atomic changes no composite explains: one intent each."""
    return [c for c in changes if c.covered_by is None]


def blockers(diff: DiffResult, gateway_notes: Mapping[str, str]) -> list[Blocker]:
    found = [
        Blocker(
            "ambiguous_pair",
            f"{pair.old_key}->{pair.new_key}",
            f'Is "{pair.new_name}" the same step as "{pair.old_name}"? Decide in the changes '
            "panel.",
        )
        for pair in diff.matching.ambiguous
    ]
    touched = {key for change in diff.changes for key in _keys(change)}
    for rule in diff.relations:
        answered = gateway_notes.get(rule.element_id, "").strip()
        if rule.needs_human_review and rule.element_id in touched and not answered:
            found.append(
                Blocker(
                    "gateway_note",
                    rule.element_id,
                    f"Gateway {rule.element_id} does not have one clear reading "
                    f"({rule.rationale.split('.')[0].lower()}). Describe how it should behave.",
                )
            )
    return found


def affected_tasks(
    change: Change, old: ActivityGraph, new: ActivityGraph, matching: Matching
) -> list[TaskRef]:
    refs: dict[str, TaskRef] = {}

    def add(key: str, role: TaskRole, graph: ActivityGraph, in_baseline: bool) -> None:
        if not graph.has(key):
            return
        activity = graph.activity(key)
        if activity.kind == "invisible" or not activity.bpmn_id:
            return
        current = refs.get(key)
        if current is None or _RANK[role] < _RANK[current.role]:
            refs[key] = TaskRef(key, activity.name or key, role, in_baseline)

    def classify(keys: Iterable[str]) -> tuple[set[str], set[str]]:
        in_old, only_new = set(), set()
        for key in keys:
            if key == change.old_key or (old.has(key) and not new.has(key)):
                in_old.add(key)
            elif new.has(key):
                baseline = matching.old_for(key)
                if baseline:
                    in_old.add(baseline)
                else:
                    only_new.add(key)
        return in_old, only_new

    # The change's own keys are its subject; keys in its details (the steps before and after an
    # inserted task, a branch target) are context. A change with no keys of its own, such as a
    # new branch, is about the keys in its details.
    subject = {k for k in (change.old_key, change.new_key) if k}
    context = _detail_keys(change) - subject
    old_keys, new_keys = classify(subject or context)
    near_old, near_new = classify(context if subject else ())

    for key in old_keys:
        add(key, "changed", old, True)
    for key in new_keys:
        add(key, "new", new, False)
    for key in near_old:
        add(key, "neighbour", old, True)
    for key in near_new:
        add(key, "new", new, False)
    for key in old_keys:
        for neighbour in _named_neighbours(old, key):
            add(neighbour, "neighbour", old, True)
    for key in new_keys:
        for neighbour in _named_neighbours(new, key):
            baseline = matching.old_for(neighbour)
            if baseline:
                add(baseline, "neighbour", old, True)
    return sorted(refs.values(), key=lambda r: (_RANK[r.role], r.key))


def relevant_links(tasks: Sequence[TaskRef], links: Iterable[LinkView]) -> list[LinkView]:
    """Links of the baseline tasks, best first: confirmed before suggested, the changed task
    before its neighbours. Rejected and stale links say nothing about the code as it is."""
    role = {t.key: t.role for t in tasks if t.in_baseline}
    usable = [
        link
        for link in links
        if link.activity_id in role and link.status != "rejected" and not link.stale
    ]
    return sorted(
        usable,
        key=lambda link: (
            link.status != "confirmed",
            _RANK[role[link.activity_id]],
            -(1.0 if link.confidence is None else link.confidence),
            link.target.key,
        ),
    )


_RANK: dict[TaskRole, int] = {"changed": 0, "new": 0, "neighbour": 1}


def _keys(change: Change) -> set[str]:
    """Every activity key a change names, in its own fields or in its details."""
    return {k for k in (change.old_key, change.new_key) if k} | _detail_keys(change)


def _detail_keys(change: Change) -> set[str]:
    return {key for value in change.details.values() for key in _strings(value)}


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list | tuple | set):
        for item in value:
            yield from _strings(item)


def _named_neighbours(graph: ActivityGraph, key: str) -> list[str]:
    """The nearest tasks before and after, looking through invisible tasks and events."""
    found: list[str] = []
    for forward in (False, True):
        seen = {key}
        frontier = [key]
        while frontier:
            current = frontier.pop()
            step = graph.successors(current) if forward else graph.predecessors(current)
            for nxt in step:
                if nxt in seen:
                    continue
                seen.add(nxt)
                if graph.activity(nxt).kind == "task":
                    found.append(nxt)
                else:  # invisible tasks and intermediate events are looked through
                    frontier.append(nxt)
    return found
