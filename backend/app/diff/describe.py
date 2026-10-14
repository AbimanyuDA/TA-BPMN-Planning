"""Plain-English wording for activities, relations and task types, used in change summaries."""

from app.bpmn.activity_graph import Activity, ActivityGraph, Relation

_INVISIBLE = {
    "skip": "an invisible skip path",
    "redo": "an invisible loop back",
    "stack": "an invisible routing step",
}
_TASK_TYPES = {
    "task": "task",
    "userTask": "user task",
    "manualTask": "manual task",
    "serviceTask": "service task",
    "scriptTask": "script task",
    "businessRuleTask": "business rule task",
    "sendTask": "send task",
    "receiveTask": "receive task",
    "callActivity": "call activity",
}
_ROUTES = {
    ("SEQUENCE", "NONE"): "directly",
    ("XOR", "SPLIT"): "through an exclusive choice (XOR)",
    ("XOR", "JOIN"): "through an exclusive merge (XOR)",
    ("AND", "SPLIT"): "through a parallel split (AND)",
    ("AND", "JOIN"): "through a synchronisation (AND)",
    ("OR", "SPLIT"): "through an inclusive choice (OR)",
    ("OR", "JOIN"): "through an inclusive merge (OR)",
}


def name_of(activity: Activity) -> str:
    if activity.kind == "invisible":
        return _INVISIBLE[activity.invisible_kind or "stack"]
    return f'"{activity.name or activity.key}"'


def label(graph: ActivityGraph, key: str) -> str:
    return name_of(graph.activity(key)) if graph.has(key) else f'"{key}"'


def with_lane(activity: Activity) -> str:
    return f"{name_of(activity)} ({activity.lane})" if activity.lane else name_of(activity)


def task_type(bpmn_type: str) -> str:
    return _TASK_TYPES.get(bpmn_type, bpmn_type)


def route(relation: Relation) -> str:
    return _ROUTES.get((relation.type, relation.role), f"through {relation.type} {relation.role}")
