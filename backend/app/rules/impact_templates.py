"""What each kind of BPMN change obliges the plan to look at, per layer.

These are hypotheses, not conclusions: the planner must either back each item with code evidence or
mark it not applicable with a reason. Keys are "<CHANGE_TYPE>.<variant>" with "<CHANGE_TYPE>" as the
fallback; see `variant_of` in app.rules.templates for how the variant is chosen.
"""

from app.diff.changes import Layer

Item = tuple[Layer, str, str]  # layer, id, text

# The frontend chain (docs/plans/m24-rantai-frontend.md): a step people perform or see reaches the
# screen through a client function, shows the errors its rules raise, and has component tests.
# Plans stopped at the backend without these items.
_CLIENT: Item = (
    "api",
    "client",
    "Frontend client function the screen calls, with its request and response types",
)
_COMPONENT_TESTS: Item = (
    "test",
    "ui",
    "Component tests of the screen that changes: what it shows and what it sends",
)
_READ: Item = (
    "api",
    "read",
    "Response fields or a read endpoint that return the stored result to the screens showing it",
)

_USER_STEP: list[Item] = [
    ("ui", "screen", "Screen or form where the actor performs this step"),
    ("style", "screen", "Styles for that screen, reusing existing components and tokens"),
    ("api", "endpoint", "Endpoint that records the step, with input validation"),
    _CLIENT,
    (
        "api",
        "errors",
        "Error code and HTTP status for each rule the step can break, as the screen shows them",
    ),
    ("usecase", "handler", "Use case or service that applies the step's business rules"),
    ("state", "transition", "Status the document enters, and the transitions into and out of it"),
    ("db", "schema", "Columns or tables for data the step captures, plus the new status value"),
    (
        "ui",
        "status_label",
        "Label of the new status, and the lists and panels that show the step's data",
    ),
    ("test", "flow", "Tests for the transition, its permission check and the rejected path"),
    _COMPONENT_TESTS,
]
_SERVICE_STEP: list[Item] = [
    ("usecase", "automation", "Automated handler that performs the step"),
    ("api", "trigger", "What triggers it: a call from the previous step, a job or an event"),
    ("db", "result", "Table or columns for what the step produces, when someone reads it later"),
    ("state", "transition", "Status the document enters, and the transitions into and out of it"),
    ("ui", "status", "Where users see the outcome or status of the automated step"),
    _READ,
    _CLIENT,
    ("test", "flow", "Tests for the automated step and for its failure handling"),
    _COMPONENT_TESTS,
]
# Like a removed one, an added none event usually marks an outcome another step already records.
_EVENT: list[Item] = [
    ("state", "outcome", "Status or flag that records the outcome, often one that exists already"),
    ("usecase", "handler", "Code that raises or listens to the event, often none"),
    ("test", "flow", "Tests that assert the event itself, if code raises it"),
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
# A system step has no screen of its own; what is left behind is its handler and whatever
# started it or showed its result.
_REMOVED_SERVICE_STEP: list[Item] = [
    ("usecase", "remove", "Automated handler of the step, to delete or bypass"),
    ("api", "trigger", "What started it: a call from the previous step, a job or an event"),
    ("state", "transition", "Transitions to reconnect so documents skip the removed status"),
    ("ui", "status", "Where users saw the outcome of the step"),
    ("db", "migration", "Data only the step wrote, and records already in its status"),
    ("test", "update", "Tests to delete or rewrite"),
]
# A none event usually only marks an outcome in the diagram. Dropping the marker does not drop the
# outcome: the status that records it stays unless the BPMN removes the path that leads there.
_REMOVED_EVENT: list[Item] = [
    (
        "state",
        "outcome",
        "Status or flag that records the outcome; it stays while the path to it remains",
    ),
    ("usecase", "handler", "Code that raises or listens to the event, often none"),
    ("test", "flow", "Tests that assert the event itself"),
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

# Stacked branching (docs/metode-invisible-non-prime.md §6). The invisible non-prime task says how
# the block behind a choice synchronises: XOR-AND waits for every branch, XOR-OR only for the
# branches chosen, AND-OR has one block of each and must know which one a case is in.
_XOR_AND: list[Item] = [
    (
        "state",
        "sync_all",
        "Status that waits until every parallel branch of the block has finished",
    ),
    ("usecase", "guard", "Condition of the choice that sends a case into the parallel block"),
    ("usecase", "complete_each", "Action that completes each parallel branch on its own"),
    ("api", "parallel", "Endpoint per branch, or one endpoint that knows which branch is done"),
    ("ui", "progress", "Where people see which branches are done and which are still open"),
    (
        "usecase",
        "after_block",
        "The step after the block refuses to start while any of its branches is still open",
    ),
    _CLIENT,
    (
        "test",
        "branches",
        "Tests for the other outcome of the choice, all branches done, and one branch still open",
    ),
    _COMPONENT_TESTS,
]
# Keeping the choice (multi-choice) and waiting for it (synchronising merge) are two patterns;
# as one item, plans kept the choice in a table and left the status as it was.
_XOR_OR: list[Item] = [
    ("state", "record_chosen", "Record of which branches were chosen for the case"),
    (
        "state",
        "sync_chosen",
        "Status that waits until every chosen branch has finished; the case moves on only then",
    ),
    (
        "usecase",
        "choose",
        "Rule for choosing: at least one branch, and which combinations are allowed",
    ),
    (
        "usecase",
        "after_block",
        "The step after the block refuses to start while a chosen branch is still open",
    ),
    ("api", "choice", "Request field that carries the chosen branches"),
    ("ui", "choice", "Control that lets a person pick one or more of the branches"),
    _CLIENT,
    ("test", "combinations", "Tests for one branch, several branches and an empty choice"),
    _COMPONENT_TESTS,
]
_BLOCKS: list[Item] = [
    ("state", "which_block", "Status that records which block a case is in"),
    ("test", "blocks", "Tests for each block and for a case moving to the wrong block"),
]
_AND_OR: list[Item] = [*_XOR_AND, *_XOR_OR, *_BLOCKS]
_STACK = {"XOR-AND": _XOR_AND, "XOR-OR": _XOR_OR, "AND-OR": _AND_OR}
# A block put on a path that already ran changes what the tests of that path expect.
_EXISTING_TESTS: Item = (
    "test",
    "existing",
    "Existing tests of the path that now runs through the block, to update",
)
# The same stacks when only the system works in the block: the code that runs the block
# synchronises it, so the items are about running every branch and storing the results together.
_XOR_AND_SYSTEM: list[Item] = [
    (
        "state",
        "sync_all",
        "Results of every branch stored together in one transaction, none without the others",
    ),
    ("usecase", "guard", "Condition of the choice that sends a case into the block"),
    ("usecase", "run_all", "The action after the choice runs every branch of the block"),
    (
        "test",
        "branches",
        "Tests that every branch's result is stored and that one failure stores none",
    ),
]
_XOR_OR_SYSTEM: list[Item] = [
    (
        "state",
        "sync_chosen",
        "Record of the branches the system chose; the merge waits for those only",
    ),
    ("usecase", "choose", "Rule the system uses to choose the branches, at least one"),
    ("test", "combinations", "Tests for one branch, several branches and no branch chosen"),
]
# Nobody acts in a system block, but people still see what it stored.
_SYSTEM_RESULT: list[Item] = [
    _READ,
    (
        "ui",
        "result",
        "Screen that shows what the block's branches stored, refreshed after the step",
    ),
    _COMPONENT_TESTS,
]
_STACK_SYSTEM = {
    "XOR-AND": [*_XOR_AND_SYSTEM, *_SYSTEM_RESULT],
    "XOR-OR": [*_XOR_OR_SYSTEM, *_SYSTEM_RESULT],
    "AND-OR": [*_XOR_AND_SYSTEM, *_XOR_OR_SYSTEM, *_BLOCKS, *_SYSTEM_RESULT],
}
_MIGRATE: Item = (
    "state",
    "migrate",
    "Cases already waiting under the old rule, such as both approvals when one is now enough",
)

TEMPLATES: dict[str, list[Item]] = {
    "SEMANTIC_CONTRACT_CHANGED": [
        (
            "api",
            "contract",
            "Validate changed inputs and permissions against the business contract",
        ),
        (
            "usecase",
            "contract",
            "Apply changed preconditions, effects and transaction requirements",
        ),
        ("state", "contract", "Reconcile changed pre-state and post-state requirements"),
        ("ui", "contract", "Reconcile roles, fields, errors and visible action requirements"),
        ("db", "contract", "Check persistence implications of changed data and effects"),
        ("test", "contract", "Test changed acceptance criteria and denied or failed outcomes"),
    ],
    # A note is the business's own words; the planner reads what it asks for.
    "NOTE_CHANGED": [
        ("usecase", "rule", "Code that applies the rule the note states, or stops applying it"),
        ("api", "validation", "Validation, error or response field the rule needs"),
        ("ui", "feedback", "What people see because of the rule: a message, a value, a hint"),
        ("db", "data", "Data the rule reads or writes, if the project does not have it yet"),
        ("test", "rule", "Tests for the rule, at its edge and on both sides of it"),
    ],
    "ACTIVITY_ADDED.user": _USER_STEP,
    "ACTIVITY_ADDED.service": _SERVICE_STEP,
    "ACTIVITY_ADDED.event": _EVENT,
    "ACTIVITY_ADDED": _USER_STEP,
    "INSERT_TASK.user": _USER_STEP,
    "INSERT_TASK.service": _SERVICE_STEP,
    "INSERT_TASK.event": _EVENT,
    "INSERT_TASK": _USER_STEP,
    "ACTIVITY_REMOVED.service": _REMOVED_SERVICE_STEP,
    "ACTIVITY_REMOVED.event": _REMOVED_EVENT,
    "ACTIVITY_REMOVED": _REMOVED_STEP,
    "REMOVE_TASK_WITH_REWIRE.service": _REMOVED_SERVICE_STEP,
    "REMOVE_TASK_WITH_REWIRE.event": _REMOVED_EVENT,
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
    "ADD_DECISION": [
        ("state", "guard", "Guard that evaluates the condition, from data the process already has"),
        ("usecase", "branch", "What happens on each outcome, the default one included"),
        ("ui", "outcome", "Where people see which way it went, or choose it if a person decides"),
        ("api", "decision", "Request field or response that carries the outcome"),
        ("test", "branches", "One test per outcome and one at the edge of the condition"),
    ],
    "REMOVE_DECISION": [
        ("state", "guard", "Guard of the removed decision, and the transitions it chose between"),
        ("usecase", "branch", "Logic of the branches that are gone, and the path that remains"),
        ("ui", "decision", "Controls or messages that showed the choice"),
        ("db", "migration", "Records already on a branch that no longer exists"),
        ("test", "branches", "Tests for the removed outcomes"),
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
    "STACK_FORMED": [
        ("state", "sync", "Synchronisation where the stacked block merges again"),
        ("test", "branches", "Tests for each outcome of the choice and each branch of the block"),
    ],
    **{f"STACK_FORMED.{kind}": [*items, _EXISTING_TESTS] for kind, items in _STACK.items()},
    **{
        f"STACK_FORMED.{kind}.system": [*items, _EXISTING_TESTS]
        for kind, items in _STACK_SYSTEM.items()
    },
    "STACK_DISSOLVED": [
        ("state", "sync_remove", "Synchronisation of the old block, to remove or loosen"),
        ("usecase", "guard", "Condition that sent a case into the block, and what replaces it"),
        ("db", "migration", "Cases still waiting inside the old block"),
        ("test", "update", "Tests of the old block to rewrite"),
    ],
    "STACK_TYPE_CHANGED": [_MIGRATE, ("test", "update", "Tests of the old rule to rewrite")],
    **{f"STACK_TYPE_CHANGED.{kind}": [*items, _MIGRATE] for kind, items in _STACK.items()},
    **{
        f"STACK_TYPE_CHANGED.{kind}.system": [*items, _MIGRATE]
        for kind, items in _STACK_SYSTEM.items()
    },
    "STACK_BRANCH_ADDED": [
        ("state", "sync_update", "Synchronisation that now also covers the new branch"),
        ("usecase", "complete_each", "Action that completes the new branch"),
        ("ui", "progress", "Where the new branch shows next to the others"),
        ("test", "branches", "Tests that include the new branch"),
    ],
    "STACK_BRANCH_REMOVED": [
        ("state", "sync_update", "Synchronisation that no longer waits for the removed branch"),
        ("db", "migration", "Cases waiting on the removed branch"),
        ("test", "update", "Tests of the removed branch to rewrite"),
    ],
    "STACK_COMBINED": [
        *_BLOCKS,
        ("state", "migrate", "Cases already inside the block that was there before"),
    ],
}
