"""What a plan keeps of each BPMN change, so the plan page can colour the diagram."""

from app.plans.models import ChangeRef
from tests.unit.test_differ import P2P, diff_xml, edited


def test_a_change_keeps_the_bpmn_ids_of_its_element_before_and_after() -> None:
    renamed = edited(('name="Review purchase request"', 'name="Check purchase request"'))
    (change,) = [
        ChangeRef.of(c) for c in diff_xml(P2P, renamed).changes if c.type == "ACTIVITY_RENAMED"
    ]

    assert (change.old_key, change.new_key) == ("PUR-PR-003", "PUR-PR-003")


def test_an_old_plan_without_keys_still_reads() -> None:
    old = ChangeRef.model_validate(
        {"id": "ACTIVITY_ADDED:X", "type": "ACTIVITY_ADDED", "summary": "", "needs_human": False}
    )

    assert old.old_key is None and old.new_key is None
