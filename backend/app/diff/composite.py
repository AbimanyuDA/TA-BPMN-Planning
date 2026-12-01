"""Composite changes: one intent ("insert an approval step") explaining several atomic changes.

Atomic changes stay in the result; a composite lists them in `parts`, and they point back to it
through `covered_by`. Each atomic change is explained by at most one composite.
"""

from collections.abc import Callable
from dataclasses import replace

from app.bpmn.activity_graph import ActivityGraph
from app.diff.changes import Change
from app.diff.describe import label, name_of, with_lane
from app.diff.matcher import Matching, MatchPair

RELATION_TYPES = ("RELATION_TYPE_CHANGED", "SUCCESSOR_ADDED", "SUCCESSOR_REMOVED")
# For these the first part is the change the composite is about (the added step, the new branch).
# If another composite already explains it, this one is not reported at all.
ANCHORED = frozenset({"INSERT_TASK", "REMOVE_TASK_WITH_REWIRE", "ADD_BRANCH", "REMOVE_BRANCH"})


def with_composites(
    changes: list[Change], old: ActivityGraph, new: ActivityGraph, matching: Matching
) -> list[Change]:
    finder = _Finder(changes, old, new, matching)
    # Moves come before branch changes: when a task moves in front of a decision, the decision's
    # outcomes move with it, which is not a branch being added or removed.
    composites = (
        finder.inserts()
        + finder.removals()
        + finder.moves()
        + finder.branch_changes()
        + finder.parallel_changes()
    )
    owner: dict[str, str] = {}
    kept: list[Change] = []
    for composite in composites:
        if composite.type in ANCHORED and composite.parts[0] in owner:
            continue
        parts = tuple(dict.fromkeys(p for p in composite.parts if p not in owner))
        if not parts:
            continue
        owner.update(dict.fromkeys(parts, composite.id))
        contracts: dict[str, dict[str, object]] = {"baseline": {}, "draft": {}}
        for child in changes:
            if child.id in parts:
                for version, actions in child.details.get("semantic_contracts", {}).items():
                    contracts[version].update(actions)
        details = composite.details
        if any(contracts.values()):
            details = {**details, "semantic_contracts": contracts}
        kept.append(replace(composite, parts=parts, details=details))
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
        """An added step that took the place of a direct link between steps that still exist."""
        found = []
        for change in (c for c in self.changes if c.type == "ACTIVITY_ADDED"):
            key = change.new_key or ""
            links = [
                (before, after)
                for before, after in self._neighbours_matched(self.new, key, self.m.old_for)
                if self._was_linked(before, after) and after not in self.new.successors(before)
            ]
            if not links:
                continue
            befores = sorted({b for b, _ in links})
            afters = sorted({a for _, a in links})
            activity = self.new.activity(key)
            where = (
                f"between {label(self.new, befores[0])} and {label(self.new, afters[0])}"
                if len(befores) == len(afters) == 1
                else f"after {_names(self.new, set(befores))}, "
                f"before {_names(self.new, set(afters))}"
            )
            found.append(
                Change(
                    id=f"INSERT_TASK:{key}",
                    type="INSERT_TASK",
                    category="composite",
                    summary=f"Inserted {with_lane(activity)} {where}.",
                    new_key=key,
                    details={
                        **change.details,
                        "after": befores[0],
                        "before": afters[0],
                        "after_all": befores,
                        "before_all": afters,
                    },
                    needs_human=change.needs_human,
                    parts=(
                        change.id,
                        *(
                            i
                            for b in befores
                            for i in self._ids("SUCCESSOR_ADDED", new_key=b, target=key)
                        ),
                        *(
                            i
                            for b, a in links
                            for i in self._ids(
                                "SUCCESSOR_REMOVED",
                                old_key=self.m.old_for(b),
                                target_old=self.m.old_for(a),
                            )
                        ),
                    ),
                )
            )
        return found

    def _was_linked(self, new_before: str, new_after: str) -> bool:
        old_before, old_after = self.m.old_for(new_before), self.m.old_for(new_after)
        return old_after in self.old.successors(old_before or "")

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
            if bool(was) == bool(now) or self._or_split_on_other_side(pair, bool(now)):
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
                    parts=tuple(self._relation_ids_from({pair.new_key, *branches})),
                )
            )
        return found

    def _or_split_on_other_side(self, pair: MatchPair, parallel_now: bool) -> bool:
        """AND turned into OR, or back: the branches could run side by side before and still can,
        only which of them must run changed. That is a relation type change, not a change of
        order, and the atomic RELATION_TYPE_CHANGED says so."""
        graph, key = (self.old, pair.old_key) if parallel_now else (self.new, pair.new_key)
        return any((r.type, r.role) == ("OR", "SPLIT") for r in graph.outgoing(key))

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
                    parts=(
                        change.id,
                        *self._ids("RELATION_TYPE_CHANGED", new_key=change.new_key),
                        *(
                            self._ids("ACTIVITY_ADDED", new_key=target)
                            if added
                            else self._ids("ACTIVITY_REMOVED", old_key=target)
                        ),
                    ),
                )
            )
        return found

    def moves(self) -> list[Change]:
        moved = [pair for pair in self.m.pairs if self._has_moved(pair.old_key, pair.new_key)]
        keys = {pair.new_key for pair in moved}
        found: list[Change] = []
        done: set[str] = set()
        for pair in moved:
            if pair.new_key in done:
                continue
            partner = self._swap_partner(pair.old_key, pair.new_key, keys - done)
            if partner is not None:
                done |= {pair.new_key, partner}
                found.append(self._swap(pair.new_key, partner))
                continue
            done.add(pair.new_key)
            activity = self.new.activity(pair.new_key)
            new_preds = set(self.new.predecessors(pair.new_key))
            new_succs = set(self.new.successors(pair.new_key))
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

    def _has_moved(self, old_key: str, new_key: str) -> bool:
        if self.new.activity(new_key).kind != "task":
            return False
        old_preds = {self.m.new_for(p) for p in self.old.predecessors(old_key)}
        old_succs = {self.m.new_for(s) for s in self.old.successors(old_key)}
        return old_preds != set(self.new.predecessors(new_key)) and old_succs != set(
            self.new.successors(new_key)
        )

    def _swap_partner(self, old_key: str, new_key: str, candidates: set[str]) -> str | None:
        """Two neighbours that changed places: Y followed X before and precedes it now."""
        for later in self.old.successors(old_key):
            partner = self.m.new_for(later)
            if partner in candidates and partner in self.new.predecessors(new_key):
                return partner
        return None

    def _swap(self, first: str, second: str) -> Change:
        old_keys = {self.m.old_for(first) or first, self.m.old_for(second) or second}
        return Change(
            id=f"MOVE_TASK:{first}+{second}",
            type="MOVE_TASK",
            category="composite",
            summary=f"Swapped {label(self.new, first)} and {label(self.new, second)}.",
            old_key=self.m.old_for(first),
            new_key=first,
            details={"swapped": [first, second]},
            parts=tuple(self._relation_ids_around({first, second}, old_keys)),
        )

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

    def _relation_ids_from(self, new_sources: set[str]) -> list[str]:
        """Relation changes on links leaving these steps."""
        return [c.id for c in self.changes if c.type in RELATION_TYPES and c.new_key in new_sources]

    def _relation_ids_around(self, new_keys: set[str], old_keys: set[str]) -> list[str]:
        """Relation changes on links entering or leaving these steps."""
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
