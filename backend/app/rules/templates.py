from dataclasses import replace

from app.diff.changes import Change, ChecklistItem
from app.rules.impact_templates import TEMPLATES

USER_TASKS = frozenset({"userTask", "manualTask", "task"})
SERVICE_TASKS = frozenset(
    {"serviceTask", "scriptTask", "businessRuleTask", "sendTask", "receiveTask", "callActivity"}
)


def task_kind(bpmn_type: str) -> str:
    if bpmn_type in USER_TASKS:
        return "user"
    if bpmn_type in SERVICE_TASKS:
        return "service"
    return "event" if bpmn_type.endswith("Event") else "other"


def variant_of(change: Change) -> str | None:
    details = change.details
    if change.type == "TASK_TYPE_CHANGED":
        return f"{task_kind(details['from'])}_to_{task_kind(details['to'])}"
    if change.type.startswith("STACK_"):
        # The stack the structure ends up as decides what synchronisation the code needs, and
        # who works in the block decides how: people complete branches, the system runs them.
        kind = details.get("to") or details.get("stack")
        if not kind:
            return None
        return f"{kind}.system" if details.get("system_block") else str(kind)
    if change.type in ("RELATION_TYPE_CHANGED", "ADD_BRANCH", "REMOVE_BRANCH"):
        return str(details.get("to_type") or details.get("type"))
    if "activity_type" in details:
        return task_kind(details["activity_type"])
    return None


# A call activity points at another process; adding, moving, renaming or removing the pointer has
# no code of its own. The called process's own plan covers that code (M10). A manual task is, by
# the BPMN definition, done without any application, so it has no code either.
NO_CODE_TYPES = frozenset({"callActivity", "manualTask"})
_POINTER_CHANGES = frozenset(
    {
        "ACTIVITY_ADDED",
        "INSERT_TASK",
        "ACTIVITY_REMOVED",
        "REMOVE_TASK_WITH_REWIRE",
        "ACTOR_CHANGED",
        "ACTIVITY_RENAMED",
    }
)


def checklist_for(change: Change) -> tuple[ChecklistItem, ...]:
    kind = str(change.details.get("activity_type") or "")
    if change.type in _POINTER_CHANGES and kind in NO_CODE_TYPES:
        return ()
    if change.type == "ACTOR_CHANGED" and kind.endswith("Event"):
        return ()  # an event marks a point; who it belongs to changes no code
    variant = variant_of(change)
    items = TEMPLATES.get(f"{change.type}.{variant}") or TEMPLATES.get(change.type, [])
    seen: set[str] = set()
    checklist = []
    for layer, item_id, text in items:
        full_id = f"{layer}.{item_id}"
        if full_id not in seen:
            seen.add(full_id)
            checklist.append(ChecklistItem(full_id, layer, _with_branches(change, full_id, text)))
    return tuple(checklist)


# Which branches an item is about: the parallel block's, the chosen block's, or all of them.
_PARALLEL_ITEMS = frozenset(
    {"state.sync_all", "usecase.complete_each", "api.parallel", "ui.progress", "test.branches"}
)
_CHOSEN_ITEMS = frozenset(
    {
        "state.record_chosen",
        "state.sync_chosen",
        "usecase.choose",
        "api.choice",
        "ui.choice",
        "test.combinations",
    }
)


def _with_branches(change: Change, item_id: str, text: str) -> str:
    """Every item of a stack is about its branches; naming them keeps the planner from reading
    an item as being about some other part of the process, and from offering one branch of two.
    In AND-OR each item names the branches of its own block."""
    if not change.type.startswith("STACK_"):
        return text
    key = (
        "parallel_branches"
        if item_id in _PARALLEL_ITEMS
        else "chosen_branches"
        if item_id in _CHOSEN_ITEMS
        else "branches"
    )
    branches = change.details.get(key) or change.details.get("branches")
    if not isinstance(branches, list) or not branches:
        return text
    return f"{text} ({', '.join(str(b) for b in branches)})"


def with_checklists(changes: list[Change]) -> list[Change]:
    """Composites carry the checklist; the atomic changes they explain don't repeat it.

    The template variant is recorded in the details, so readers can see which checklist applied.
    """
    result = []
    for change in changes:
        if change.covered_by:
            result.append(change)
            continue
        variant = variant_of(change)
        details = {**change.details, "variant": variant} if variant else change.details
        result.append(replace(change, details=details, checklist=checklist_for(change)))
    return result
