from dataclasses import dataclass, field
from typing import Any, Literal

ChangeType = Literal[
    # node
    "ACTIVITY_ADDED",
    "ACTIVITY_REMOVED",
    "ACTIVITY_RENAMED",
    "TASK_TYPE_CHANGED",
    "SEMANTIC_CONTRACT_CHANGED",
    "NOTE_CHANGED",
    "ACTOR_CHANGED",
    # relation
    "RELATION_TYPE_CHANGED",
    "SUCCESSOR_ADDED",
    "SUCCESSOR_REMOVED",
    "CONDITION_CHANGED",
    # data and events
    "DATA_IO_CHANGED",
    "EXCEPTION_PATH_ADDED",
    "EXCEPTION_PATH_REMOVED",
    "MESSAGE_FLOW_CHANGED",
    # actors
    "LANE_ADDED",
    "LANE_REMOVED",
    # composite: one intent explaining several atomic changes
    "INSERT_TASK",
    "REMOVE_TASK_WITH_REWIRE",
    "MOVE_TASK",
    "ADD_BRANCH",
    "REMOVE_BRANCH",
    "ADD_DECISION",
    "REMOVE_DECISION",
    "PARALLELIZE",
    "SERIALIZE",
    # stacked branching: invisible non-prime tasks compared (diff/stack_changes.py)
    "STACK_FORMED",
    "STACK_DISSOLVED",
    "STACK_TYPE_CHANGED",
    "STACK_BRANCH_ADDED",
    "STACK_BRANCH_REMOVED",
    "STACK_COMBINED",
]
Category = Literal["node", "relation", "data", "actor", "composite"]
Layer = Literal["ui", "style", "api", "usecase", "db", "state", "test"]


@dataclass(frozen=True)
class ChecklistItem:
    """Something the plan must address for a change, or explicitly declare not applicable."""

    id: str
    layer: Layer
    text: str


@dataclass(frozen=True)
class Change:
    id: str
    type: ChangeType
    category: Category
    summary: str
    old_key: str | None = None
    new_key: str | None = None
    details: dict[str, Any] = field(default_factory=dict, hash=False, compare=True)
    needs_human: bool = False
    parts: tuple[str, ...] = ()  # atomic change ids a composite explains
    covered_by: str | None = None  # composite id that explains this atomic change
    checklist: tuple[ChecklistItem, ...] = ()
