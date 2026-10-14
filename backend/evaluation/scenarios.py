"""E1 scenarios: changes to Simple-ERP's procure-to-pay process, each labelled with the changes a
correct diff reports. Labels follow the BPMN semantics of the edit, not the diff's output.

A label is (change type, an activity key the change involves), in the original ids.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from evaluation.bpmn_edit import BpmnEdit

PROCESS_ID = "P2P-L2-001"
BASELINE = Path(__file__).parents[1] / "tests/fixtures/bpmn/simple-erp/l2-procure-to-pay.bpmn"

Label = tuple[str, str]


@dataclass(frozen=True)
class Scenario:
    id: str
    description: str
    edit: Callable[[BpmnEdit], object]
    expected: frozenset[Label]


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "insert-user-task",
        'Insert "Check budget" between "Submit" and "Review purchase request"',
        lambda e: e.insert_between("PUR-PR-002", "PUR-PR-003", "PUR-PR-004", "Check budget"),
        frozenset({("INSERT_TASK", "PUR-PR-004")}),
    ),
    Scenario(
        "insert-service-task",
        'Insert an automated "Notify supplier" after "Issue purchase order"',
        lambda e: e.insert_between(
            "PUR-PO-002", "GW-P2P-RECEIVE-MERGE", "PUR-PO-003", "Notify supplier", "serviceTask"
        ),
        frozenset({("INSERT_TASK", "PUR-PO-003")}),
    ),
    Scenario(
        "remove-task",
        'Remove "Issue purchase order", and with it the purchase order message to the supplier',
        lambda e: e.remove("PUR-PO-002"),
        frozenset(
            {("REMOVE_TASK_WITH_REWIRE", "PUR-PO-002"), ("MESSAGE_FLOW_CHANGED", "PUR-PO-002")}
        ),
    ),
    Scenario(
        "move-task",
        'Move "Submit purchase request" after "Review purchase request"',
        lambda e: e.move("PUR-PR-002", "PUR-PR-003", "GW-P2P-APPROVED"),
        frozenset({("MOVE_TASK", "PUR-PR-002")}),
    ),
    Scenario(
        "add-branch",
        'Large orders take an extra "Approve large order" step before they are issued',
        lambda e: e.add_alternative(
            "PUR-PO-001", "PUR-PO-002", "PUR-PO-003", "Approve large order", "amount > 100000000"
        ),
        frozenset({("ADD_BRANCH", "PUR-PO-001"), ("INSERT_TASK", "PUR-PO-003")}),
    ),
    Scenario(
        "parallelize",
        "Create and submit the purchase request in parallel",
        lambda e: e.parallelize("PUR-PR-001", "PUR-PR-002"),
        frozenset({("PARALLELIZE", "PUR-PR-001")}),
    ),
    Scenario(
        "change-actor",
        "The Operator, not the Admin, reviews purchase requests",
        lambda e: e.move_to_lane("PUR-PR-003", "Operator"),
        frozenset({("ACTOR_CHANGED", "PUR-PR-003")}),
    ),
    Scenario(
        "change-task-type",
        "Three-way matching is done by a person instead of the system",
        lambda e: e.change_type("PUR-INV-002", "userTask"),
        frozenset({("TASK_TYPE_CHANGED", "PUR-INV-002")}),
    ),
    Scenario(
        "change-condition",
        "Documents close when the outstanding amount is zero or less",
        lambda e: e.set_condition("FLOW-P2P-020", "outstandingAmount <= 0"),
        frozenset({("CONDITION_CHANGED", "PUR-CLOSE-001")}),
    ),
    Scenario(
        "rename",
        'Rename "Receive goods" to "Record goods receipt"',
        lambda e: e.rename("PUR-GR-001", "Record goods receipt"),
        frozenset({("ACTIVITY_RENAMED", "PUR-GR-001")}),
    ),
    Scenario(
        "combined",
        "Insert the budget check, let the Operator review, and rename goods receipt",
        lambda e: (
            e.insert_between("PUR-PR-002", "PUR-PR-003", "PUR-PR-004", "Check budget"),
            e.move_to_lane("PUR-PR-003", "Operator"),
            e.rename("PUR-GR-001", "Record goods receipt"),
        ),
        frozenset(
            {
                ("INSERT_TASK", "PUR-PR-004"),
                ("ACTOR_CHANGED", "PUR-PR-003"),
                ("ACTIVITY_RENAMED", "PUR-GR-001"),
            }
        ),
    ),
)

# Condition "reworded": names a modeller might retype when redrawing. Each is a rename too.
REWORDINGS: dict[str, str] = {
    "PUR-PR-001": "Create a purchase request",
    "PUR-PO-001": "Prepare purchase order",
    "PUR-GR-002": "Post goods receipt and update stock",
    "PUR-INV-001": "Enter supplier invoice",
    "PUR-PAY-001": "Register supplier payment",
}
