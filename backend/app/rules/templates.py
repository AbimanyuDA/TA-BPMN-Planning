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
    if change.type in ("RELATION_TYPE_CHANGED", "ADD_BRANCH", "REMOVE_BRANCH"):
        return str(details.get("to_type") or details.get("type"))
    if "activity_type" in details:
        return task_kind(details["activity_type"])
    return None


def checklist_for(change: Change) -> tuple[ChecklistItem, ...]:
    variant = variant_of(change)
    items = TEMPLATES.get(f"{change.type}.{variant}") or TEMPLATES.get(change.type, [])
    seen: set[str] = set()
    checklist = []
    for layer, item_id, text in items:
        full_id = f"{layer}.{item_id}"
        if full_id not in seen:
            seen.add(full_id)
            checklist.append(ChecklistItem(full_id, layer, text))
    return tuple(checklist)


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
