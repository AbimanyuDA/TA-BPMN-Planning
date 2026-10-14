"""Composite changes: one intent ("insert an approval step") explaining several atomic changes.

Atomic changes stay in the result; a composite lists them in `parts`, and they point back to it
through `covered_by`. Each atomic change is explained by at most one composite.
"""

from collections.abc import Callable
from dataclasses import replace

from app.bpmn.activity_graph import ActivityGraph
from app.diff.changes import Change
from app.diff.describe import label, name_of, with_lane
from app.diff.matcher import Matching

RELATION_TYPES = ("RELATION_TYPE_CHANGED", "SUCCESSOR_ADDED", "SUCCESSOR_REMOVED")


def with_composites(
    changes: list[Change], old: ActivityGraph, new: ActivityGraph, matching: Matching
) -> list[Change]:
    finder = _Finder(changes, old, new, matching)
    composites = (
        finder.inserts()
        + finder.removals()
        + finder.parallel_changes()
        + finder.branch_changes()
        + finder.moves()
    )
    owner: dict[str, str] = {}
    kept: list[Change] = []
    for composite in composites:
        parts = tuple(p for p in composite.parts if p not in owner)
        if not parts:
            continue
        owner.update(dict.fromkeys(parts, composite.id))
        kept.append(replace(composite, parts=parts))
    return kept + [replace(c, covered_by=owner[c.id]) if c.id in owner else c for c in changes]


class _Finder:
    def __init__(
        self, changes: list[Change], old: ActivityGraph, new: ActivityGraph, matching: Matching
    ) -> None:
        self.changes, self.old, self.new, self.m = changes, old, new, matching

    def _ids(self, change_type: str, **where: object) -> list[str]:
        """Ids of changes of a type whose keys or details match every `where` field."""

        def field(change: Change, name: str) -> object:
            return (
                getattr(change, name)
                if name in ("old_key", "new_key")
                else change.details.get(name)
            )

        return [
            c.id
            for c in self.changes
            if c.type == change_type and all(field(c, k) == v for k, v in where.items())
        ]

    def inserts(self) -> list[Change]:
        found = []
        for change in (c for c in self.changes if c.type == "ACTIVITY_ADDED"):
            key = change.new_key or ""
            for before, after in self._neighbours_matched(self.new, key, self.m.old_for):
                old_before, old_after = self.m.old_for(before), self.m.old_for(after)
                if old_after not in self.old.successors(old_before or ""):
                    continue
                activity = self.new.activity(key)
                found.append(
                    Change(
                        id=f"INSERT_TASK:{key}",
                        type="INSERT_TASK",
                        category="composite",
                        summary=f"Inserted {with_lane(activity)} between "
                        f"{label(self.new, before)} and {label(self.new, after)}.",
                        new_key=key,
                        details={**change.details, "after": before, "before": after},
                        needs_human=change.needs_human,
                        parts=(
                            change.id,
                            *self._ids("SUCCESSOR_ADDED", new_key=before, target=key),
                            *self._ids(
                                "SUCCESSOR_REMOVED", old_key=old_before, target_old=old_after
                            ),
                        ),
                    )
                )
                break
        return found

    def removals(self) -> list[Change]:
        found = []
        for change in (c for c in self.changes if c.type == "ACTIVITY_REMOVED"):
            key = change.old_key or ""
            for before, after in self._neighbours_matched(self.old, key, self.m.new_for):
                new_before, new_after = self.m.new_for(before), self.m.new_for(after)
                if new_after not in self.new.successors(new_before or ""):
                    continue
                found.append(
                    Change(
                        id=f"REMOVE_TASK_WITH_REWIRE:{key}",
                        type="REMOVE_TASK_WITH_REWIRE",
                        category="composite",
                        summary=f"Removed {with_lane(self.old.activity(key))}; "
                        f"{label(self.old, before)} now leads straight to "
                        f"{label(self.old, after)}.",
                        old_key=key,
                        details={**change.details, "after": before, "before": after},
                        needs_human=change.needs_human,
                        parts=(
                            change.id,
                            *self._ids("SUCCESSOR_REMOVED", old_key=before, target_old=key),
                            *self._ids("SUCCESSOR_ADDED", new_key=new_before, target=new_after),
                        ),
                    )
                )
                break
        return found

    def parallel_changes(self) -> list[Change]:
        found = []
        for pair in self.m.pairs:
            was = {
                r.target
                for r in self.old.outgoing(pair.old_key)
                if (r.type, r.role) == ("AND", "SPLIT")
            }
            now = {
                r.target
                for r in self.new.outgoing(pair.new_key)
                if (r.type, r.role) == ("AND", "SPLIT")
            }
            if bool(was) == bool(now):
                continue
            kind = "PARALLELIZE" if now else "SERIALIZE"
            branches = sorted(now) if now else sorted(was)
            graph = self.new if now else self.old
            names = ", ".join(label(graph, b) for b in branches)
            source = label(self.new, pair.new_key)
            found.append(
                Change(
                    id=f"{kind}:{pair.new_key}",
                    type=kind,  # type: ignore[arg-type]
                    category="composite",
                    summary=f"After {source}, {names} now run in parallel."
                    if now
                    else f"After {source}, {names} no longer run in parallel.",
                    old_key=pair.old_key,
                    new_key=pair.new_key,
                    details={"branches": branches},
                    parts=tuple(
                        self._relation_ids_around(
                            {pair.new_key, *branches}, {pair.old_key, *branches}
                        )
                    ),
                )
            )
        return found

    def branch_changes(self) -> list[Change]:
        found = []
        for change in self.changes:
            if (
                change.type not in ("SUCCESSOR_ADDED", "SUCCESSOR_REMOVED")
                or change.details["role"] != "SPLIT"
            ):
                continue
            branch_type = change.details["type"]
            if branch_type not in ("XOR", "OR"):
                continue
            added = change.type == "SUCCESSOR_ADDED"
            target = change.details["target"] if added else change.details["target_old"]
            graph = self.new if added else self.old
            kind = "ADD_BRANCH" if added else "REMOVE_BRANCH"
            source = label(self.new, change.new_key or "")
            found.append(
                Change(
                    id=f"{kind}:{change.new_key}>{target}",
                    type=kind,  # type: ignore[arg-type]
                    category="composite",
                    summary=f"{source} {'gained' if added else 'lost'} the outcome "
                    f"{_outcome(change)}leading to {label(graph, target)}.",
                    old_key=change.old_key,
                    new_key=change.new_key,
                    details={
                        "to" if added else "to_old": target,
                        "type": branch_type,
                        "label": change.details.get("label"),
                        "condition": change.details.get("condition"),
                    },
                    needs_human=change.needs_human,
                    parts=(change.id, *self._ids("RELATION_TYPE_CHANGED", new_key=change.new_key)),
                )
            )
        return found

    def moves(self) -> list[Change]:
        found = []
        for pair in self.m.pairs:
            activity = self.new.activity(pair.new_key)
            if activity.kind != "task":
                continue
            old_preds = {self.m.new_for(p) for p in self.old.predecessors(pair.old_key)}
            old_succs = {self.m.new_for(s) for s in self.old.successors(pair.old_key)}
            new_preds, new_succs = (
                set(self.new.predecessors(pair.new_key)),
                set(self.new.successors(pair.new_key)),
            )
            if old_preds == new_preds or old_succs == new_succs:
                continue
            found.append(
                Change(
                    id=f"MOVE_TASK:{pair.new_key}",
                    type="MOVE_TASK",
                    category="composite",
                    summary=f"Moved {name_of(activity)}: it now comes after "
                    f"{_names(self.new, new_preds)} and before {_names(self.new, new_succs)}.",
                    old_key=pair.old_key,
                    new_key=pair.new_key,
                    details={"after": sorted(new_preds), "before": sorted(new_succs)},
                    parts=tuple(self._relation_ids_around({pair.new_key}, {pair.old_key})),
                )
            )
        return found

    def _neighbours_matched(
        self, graph: ActivityGraph, key: str, counterpart: Callable[[str], str | None]
    ) -> list[tuple[str, str]]:
        """(predecessor, successor) pairs around `key` that both exist in the other version."""
        return [
            (before, after)
            for before in graph.predecessors(key)
            for after in graph.successors(key)
            if counterpart(before) and counterpart(after)
        ]

    def _relation_ids_around(self, new_keys: set[str], old_keys: set[str]) -> list[str]:
        return [
            c.id
            for c in self.changes
            if c.type in RELATION_TYPES
            and (
                c.new_key in new_keys
                or c.details.get("target") in new_keys
                or c.details.get("target_old") in old_keys
            )
        ]


def _outcome(change: Change) -> str:
    text = change.details.get("label")
    return f'"{text}" ' if text else ""


def _names(graph: ActivityGraph, keys: set[str]) -> str:
    return " and ".join(label(graph, k) for k in sorted(keys)) or "nothing"
