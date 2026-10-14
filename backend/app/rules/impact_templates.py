"""What each kind of BPMN change obliges the plan to look at, per layer.

These are hypotheses, not conclusions: the planner must either back each item with code evidence or
mark it not applicable with a reason. Keys are "<CHANGE_TYPE>.<variant>" with "<CHANGE_TYPE>" as the
fallback; see `variant_of` in app.rules.templates for how the variant is chosen.
"""

from app.diff.changes import Layer

Item = tuple[Layer, str, str]  # layer, id, text

_USER_STEP: list[Item] = [
    ("ui", "screen", "Screen or form where the actor performs this step"),
    ("style", "screen", "Styles for that screen, reusing existing components and tokens"),
    ("api", "endpoint", "Endpoint that records the step, with input validation"),
    ("usecase", "handler", "Use case or service that applies the step's business rules"),
    ("state", "transition", "Status the document enters, and the transitions into and out of it"),
    ("db", "schema", "Columns or tables for data the step captures, plus the new status value"),
    ("test", "flow", "Tests for the transition, its permission check and the rejected path"),
]
_SERVICE_STEP: list[Item] = [
    ("usecase", "automation", "Automated handler that performs the step"),
    ("api", "trigger", "What triggers it: a call from the previous step, a job or an event"),
    ("state", "transition", "Status the document enters, and the transitions into and out of it"),
    ("ui", "status", "Where users see the outcome or status of the automated step"),
    ("test", "flow", "Tests for the automated step and for its failure handling"),
]
_EVENT: list[Item] = [
    ("state", "transition", "State or flag that the event represents"),
    ("usecase", "handler", "Code that raises the event or reacts to it"),
    ("test", "flow", "Test that the event is raised and handled"),
]
_REMOVED_STEP: list[Item] = [
    ("ui", "remove", "Screens, buttons and menu entries for the step, to remove or hide"),
    ("style", "cleanup", "Styles used only by those screens"),
    ("api", "remove", "Endpoint to retire, and every client that still calls it"),
    ("usecase", "remove", "Business logic to delete or bypass"),
    ("state", "transition", "Transitions to reconnect so documents skip the removed status"),
    ("db", "migration", "Records already in the removed status, and columns that become unused"),
    ("test", "update", "Tests to delete or rewrite"),
]
_DECISION: list[Item] = [
    ("state", "guard", "Guard that decides which branch is taken"),
    ("ui", "decision", "Control where the actor makes the choice"),
    ("api", "decision", "Request field or endpoint that carries the decision"),
    ("test", "branches", "One test per branch"),
]
_PARALLEL: list[Item] = [
    ("usecase", "parallel", "Steps that now run independently, and how their results are combined"),
    ("state", "sync", "Status that waits until every branch has finished"),
    ("ui", "progress", "Showing the progress of steps that now run at the same time"),
    ("test", "parallel", "Tests for each completion order"),
]
_RELINK: list[Item] = [
    ("state", "transition", "Transition between the two steps"),
    ("usecase", "next", "Code that moves the document on to the next step"),
    ("test", "flow", "Test for the new order of steps"),
]

TEMPLATES: dict[str, list[Item]] = {
    "ACTIVITY_ADDED.user": _USER_STEP,
    "ACTIVITY_ADDED.service": _SERVICE_STEP,
    "ACTIVITY_ADDED.event": _EVENT,
    "ACTIVITY_ADDED": _USER_STEP,
    "INSERT_TASK.user": _USER_STEP,
    "INSERT_TASK.service": _SERVICE_STEP,
    "INSERT_TASK.event": _EVENT,
    "INSERT_TASK": _USER_STEP,
    "ACTIVITY_REMOVED": _REMOVED_STEP,
    "REMOVE_TASK_WITH_REWIRE": _REMOVED_STEP,
    "ACTIVITY_RENAMED": [
        ("ui", "label", "Labels, headings and messages that show the old name"),
        ("api", "docs", "API docs, operation names or enum values that use the old name"),
        ("test", "names", "Test names and fixtures that mention the old name"),
    ],
    "TASK_TYPE_CHANGED.user_to_service": [
        ("ui", "form", "Form the actor no longer fills in; replace it with a status view"),
        ("usecase", "automation", "Automated handler that now performs the step"),
        ("api", "trigger", "What triggers the automation"),
        ("state", "transition", "What moves the document forward now that nobody acts"),
        ("test", "flow", "Tests for the automated step"),
    ],
    "TASK_TYPE_CHANGED.service_to_user": [
        *_USER_STEP,
        (
            "usecase",
            "automation",
            "Automation that performed the step before: remove or disable it",
        ),
    ],
    "TASK_TYPE_CHANGED": [
        ("usecase", "handler", "How the step is carried out now"),
        ("test", "flow", "Tests for the changed step"),
    ],
    "ACTOR_CHANGED": [
        (
            "api",
            "authz",
            "Permission check on the step's endpoint: allow the new role, drop the old",
        ),
        ("ui", "visibility", "Menus, buttons and inboxes shown to the new role instead of the old"),
        ("db", "roles", "Role and permission seed data"),
        ("usecase", "assignment", "Who gets assigned or notified to do the step"),
        ("test", "authz", "Permission tests for both roles"),
    ],
    "LANE_ADDED": [
        ("db", "roles", "The new role and its permissions"),
        ("api", "authz", "Role checks that must recognise the new role"),
        ("ui", "navigation", "Navigation and landing page for users with the new role"),
        ("test", "authz", "Tests that the new role can do its steps and nothing else"),
    ],
    "LANE_REMOVED": [
        ("db", "roles", "Role to retire, and the users who still hold it"),
        ("api", "authz", "Checks that reference the role"),
        ("ui", "navigation", "Navigation entries only that role saw"),
        ("test", "authz", "Permission tests that use the role"),
    ],
    "RELATION_TYPE_CHANGED.XOR": _DECISION,
    "RELATION_TYPE_CHANGED.OR": [
        *_DECISION,
        ("state", "sync", "How completion of the chosen branches is tracked before moving on"),
    ],
    "RELATION_TYPE_CHANGED.AND": _PARALLEL,
    "RELATION_TYPE_CHANGED.SEQUENCE": [
        ("state", "transition", "The single transition that replaces the previous routing"),
        ("usecase", "cleanup", "Branching logic that is no longer needed"),
        ("test", "flow", "Test for the straight path"),
    ],
    "RELATION_TYPE_CHANGED": _RELINK,
    "SUCCESSOR_ADDED": _RELINK,
    "SUCCESSOR_REMOVED": _RELINK,
    "CONDITION_CHANGED": [
        ("usecase", "guard", "Guard expression in the domain logic"),
        ("api", "validation", "Request validation that mirrors the condition"),
        ("ui", "hint", "Messages or disabled states that explain the rule to the user"),
        ("test", "boundary", "Tests just inside and just outside the condition"),
    ],
    "DATA_IO_CHANGED": [
        ("db", "schema", "Columns or tables for the data the step now reads or writes"),
        ("api", "contract", "Request and response fields"),
        ("ui", "form", "Form fields and read-only displays"),
        ("test", "data", "Tests and fixtures with the new data"),
    ],
    "EXCEPTION_PATH_ADDED": [
        ("usecase", "exception", "Detecting the exceptional case (timeout, error, cancellation)"),
        ("state", "transition", "Status for the exceptional path"),
        ("ui", "feedback", "What the user sees when it happens"),
        ("test", "exception", "Test that triggers the exception"),
    ],
    "EXCEPTION_PATH_REMOVED": [
        ("usecase", "exception", "Exception handling to remove"),
        ("state", "transition", "Status of the removed path, and records already in it"),
        ("test", "exception", "Tests for the removed path"),
    ],
    "MESSAGE_FLOW_CHANGED": [
        (
            "api",
            "integration",
            "Integration that carries the message: email, webhook, export, import",
        ),
        ("usecase", "handler", "Code that sends or receives it"),
        ("test", "integration", "Contract or integration test"),
    ],
    "ADD_BRANCH": [
        ("state", "guard", "Guard for the new outcome"),
        ("ui", "decision", "Option for the new outcome where the decision is made"),
        ("api", "decision", "Allowed values for the decision"),
        ("usecase", "branch", "Logic for the new branch"),
        ("test", "branches", "Test for the new branch"),
    ],
    "REMOVE_BRANCH": [
        ("ui", "decision", "Option to remove from the decision"),
        ("api", "decision", "Decision value to reject from now on"),
        ("state", "guard", "Guard and transitions of the removed branch"),
        ("db", "migration", "Records already on the removed branch"),
        ("test", "branches", "Tests for the removed branch"),
    ],
    "PARALLELIZE": _PARALLEL,
    "SERIALIZE": [
        ("usecase", "order", "Order the steps now run in"),
        ("state", "transition", "Transitions that replace the synchronisation"),
        ("test", "flow", "Test for the new order"),
    ],
    "MOVE_TASK": [
        ("state", "transition", "Transitions into and out of the moved step"),
        ("usecase", "preconditions", "Preconditions the step relied on that may no longer hold"),
        ("ui", "navigation", "Where the step's screen sits in the workflow"),
        ("test", "flow", "Tests for the new order"),
    ],
}
