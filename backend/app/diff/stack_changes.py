"""Changes to stacked branching: invisible non-prime tasks compared between two versions.

The labels on the tasks (bpmn/activity_graph.py) say which stack each one stands for; this module
compares them to say what happened to the structure (docs/metode-invisible-non-prime.md §5):

- STACK_FORMED / STACK_DISSOLVED: a stack is there in one version only;
- STACK_TYPE_CHANGED: XOR-AND became XOR-OR or the other way round (the inner gateway's type);
- STACK_BRANCH_ADDED / STACK_BRANCH_REMOVED: the stack stays, its block gains or loses a branch;
- STACK_COMBINED: an XOR with one block now has an AND block and an OR block (AND-OR), or back.

A stack is identified by its SPLIT-side task; AND-OR, which has two of them under one XOR, counts
as one stack. These changes are reported beside the others: they explain the structure, and take
no atomic change away from the composites that explain the tasks.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.bpmn.activity_graph import ActivityGraph, Stack, StackKind
from app.diff.changes import Change, ChangeType
from app.diff.matcher import Matching

_BLOCK = {
    "XOR-AND": "a parallel block, all of which must finish",
    "XOR-OR": "a multi-choice block, one or more of which run",
    "AND-OR": "a parallel block and a multi-choice block",
}


@dataclass(frozen=True)
class StackUnit:
    """One stack: the SPLIT-side task (two for AND-OR) and the gateways it stands between."""

    id: str
    kind: StackKind
    taus: tuple[str, ...]
    outer: str
    inner: tuple[str, ...]


def stack_changes(old: ActivityGraph, new: ActivityGraph, matching: Matching) -> list[Change]:
    old_units, new_units = stack_units(old), stack_units(new)
    old_by_tau = {tau: unit for unit in old_units for tau in unit.taus}
    paired_old: set[str] = set()
    changes: list[Change] = []
    for unit in new_units:
        before = next(
            (
                old_by_tau[tau]
                for tau in (matching.old_for(t) for t in unit.taus)
                if tau in old_by_tau
            ),
            None,
        )
        if before is None:
            changes.append(formed_change(new, unit))
            continue
        paired_old.add(before.id)
        changes += _compared(old, new, before, unit, matching)
    changes += [_dissolved(old, u) for u in old_units if u.id not in paired_old]
    return changes


def stack_units(graph: ActivityGraph) -> list[StackUnit]:
    by_outer: dict[str, list[str]] = {}
    units: list[StackUnit] = []
    for activity in graph.activities:
        stack = activity.stack
        if stack is None or stack.side != "SPLIT":
            continue
        if stack.kind == "AND-OR":
            by_outer.setdefault(stack.outer, []).append(activity.key)
        else:
            units.append(
                StackUnit(activity.key, stack.kind, (activity.key,), stack.outer, (stack.inner,))
            )
    for outer, taus in by_outer.items():
        ordered = tuple(sorted(taus))
        inner = tuple(_stack_of(graph, t).inner for t in ordered)
        units.append(StackUnit(f"AND-OR:{outer}", "AND-OR", ordered, outer, inner))
    return sorted(units, key=lambda u: u.id)


def _stack_of(graph: ActivityGraph, tau: str) -> Stack:
    stack = graph.activity(tau).stack
    assert stack is not None
    return stack


def _branches(graph: ActivityGraph, taus: Iterable[str]) -> list[str]:
    return [t for tau in taus for t in graph.successors(tau)]


def _block_names(graph: ActivityGraph, taus: Iterable[str], gateway_type: str) -> list[str]:
    keys = [
        t
        for tau in taus
        if (pair := graph.activity(tau).pair) and pair.target_type == gateway_type
        for t in graph.successors(tau)
    ]
    return _names(graph, keys)


def _names(graph: ActivityGraph, keys: Iterable[str]) -> list[str]:
    return [graph.activity(k).name or k for k in keys]


def _quoted(names: list[str]) -> str:
    return ", ".join(f'"{n}"' for n in names)


# Task types the system performs. A block whose branches are all of these is synchronised by the
# code that runs it (one transaction); nobody completes a branch, so nobody watches its progress.
_SYSTEM_TASKS = frozenset(
    {"serviceTask", "scriptTask", "businessRuleTask", "sendTask", "receiveTask", "callActivity"}
)


def _details(graph: ActivityGraph, unit: StackUnit, **extra: object) -> dict[str, object]:
    branches = _branches(graph, unit.taus)
    return {
        "stack": unit.kind,
        "outer": unit.outer,
        "inner": unit.inner[0] if len(unit.inner) == 1 else list(unit.inner),
        "branches": _names(graph, branches),
        # Per block: the branches every case runs (AND) and the ones a case chooses from (OR).
        "parallel_branches": _block_names(graph, unit.taus, "AND"),
        "chosen_branches": _block_names(graph, unit.taus, "OR"),
        "system_block": bool(branches)
        and all(graph.activity(k).type in _SYSTEM_TASKS for k in branches),
        "parent": _stack_of(graph, unit.taus[0]).parent,
        **extra,
    }


def _change(
    change_type: ChangeType,
    unit_id: str,
    summary: str,
    details: dict[str, object],
    *,
    old_key: str | None = None,
    new_key: str | None = None,
) -> Change:
    return Change(
        id=f"{change_type}:{unit_id}",
        type=change_type,
        category="composite",
        summary=summary,
        old_key=old_key,
        new_key=new_key,
        details=details,
    )


def formed_change(graph: ActivityGraph, unit: StackUnit) -> Change:
    details = _details(graph, unit)
    names = details["branches"]
    assert isinstance(names, list)
    return _change(
        "STACK_FORMED",
        unit.id,
        f"New {unit.kind} stack: a choice now leads straight into {_BLOCK[unit.kind]} "
        f"({_quoted(names)}).",
        details,
        new_key=unit.taus[0],
    )


def _dissolved(graph: ActivityGraph, unit: StackUnit) -> Change:
    details = _details(graph, unit)
    names = details["branches"]
    assert isinstance(names, list)
    return _change(
        "STACK_DISSOLVED",
        unit.id,
        f"The {unit.kind} stack is gone: the choice no longer leads straight into "
        f"{_BLOCK[unit.kind]} ({_quoted(names)}).",
        details,
        old_key=unit.taus[0],
    )


def _compared(
    old: ActivityGraph, new: ActivityGraph, before: StackUnit, after: StackUnit, matching: Matching
) -> list[Change]:
    old_branches = _branches(old, before.taus)
    new_branches = _branches(new, after.taus)
    old_in_new = {matching.new_for(k) or f"?{k}" for k in old_branches}
    added = [k for k in new_branches if k not in old_in_new]
    new_set = set(new_branches)
    removed = [k for k in old_branches if matching.new_for(k) not in new_set]
    keys = {"old_key": before.taus[0], "new_key": after.taus[0]}

    if before.kind != after.kind:
        change_type: ChangeType = (
            "STACK_COMBINED" if "AND-OR" in (before.kind, after.kind) else "STACK_TYPE_CHANGED"
        )
        details = _details(
            new,
            after,
            **{"from": before.kind, "to": after.kind},
            branches_added=_names(new, added),
            branches_removed=_names(old, removed),
        )
        if change_type == "STACK_COMBINED" and after.kind == "AND-OR":
            summary = (
                f"The {before.kind} stack became AND-OR: the choice now leads to "
                f"{_BLOCK['AND-OR']}."
            )
        elif change_type == "STACK_COMBINED":
            summary = (
                f"The AND-OR stack became {after.kind}: the choice now leads only to "
                f"{_BLOCK[after.kind]}."
            )
        else:
            summary = (
                f"The {before.kind} stack became {after.kind}: its block is now "
                f"{_BLOCK[after.kind]}."
            )
        return [_change(change_type, after.id, summary, details, **keys)]

    changes: list[Change] = []
    if added:
        changes.append(
            _change(
                "STACK_BRANCH_ADDED",
                after.id,
                f"The {after.kind} stack gained {_quoted(_names(new, added))} in "
                f"{_BLOCK[after.kind]}.",
                _details(new, after, branches_added=_names(new, added)),
                **keys,
            )
        )
    if removed:
        changes.append(
            _change(
                "STACK_BRANCH_REMOVED",
                after.id,
                f"The {after.kind} stack lost {_quoted(_names(old, removed))} from "
                f"{_BLOCK[after.kind]}.",
                _details(new, after, branches_removed=_names(old, removed)),
                **keys,
            )
        )
    return changes
