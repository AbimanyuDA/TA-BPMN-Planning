"""What changed between two versions of a plan, step by step.

Step ids are given out again by every assembly (S1, S2, ... in layer order), so one new step
shifts the ids of all that follow. Steps are therefore matched by what they do: the layer, the
action and the code they target.
"""

from collections import defaultdict

from app.core.errors import Conflict
from app.plans.models import Frozen, Plan, Step

# Compared in this order; ids and dependencies are left out because they are renumbered.
FIELDS = ("title", "description", "rationale", "code_sketch", "acceptance_criteria", "change_ids")

StepKey = tuple[str, str, str, str | None]


class ChangedStep(Frozen):
    before: Step
    after: Step
    fields: tuple[str, ...]


class PlanComparison(Frozen):
    from_plan_id: str
    from_version: int
    to_plan_id: str
    to_version: int
    added: tuple[Step, ...]
    removed: tuple[Step, ...]
    changed: tuple[ChangedStep, ...]
    unchanged: int
    constraints_added: tuple[str, ...]


def compare(old: Plan, new: Plan) -> PlanComparison:
    if old.process_id != new.process_id:
        raise Conflict("Only versions of the same plan can be compared.", code="PLAN_MISMATCH")
    waiting: dict[StepKey, list[Step]] = defaultdict(list)
    for step in old.steps:
        waiting[_key(step)].append(step)
    added: list[Step] = []
    changed: list[ChangedStep] = []
    unchanged = 0
    for step in new.steps:
        same_place = waiting.get(_key(step))
        if not same_place:
            added.append(step)
            continue
        before = same_place.pop(0)
        fields = tuple(f for f in FIELDS if getattr(before, f) != getattr(step, f))
        if fields:
            changed.append(ChangedStep(before=before, after=step, fields=fields))
        else:
            unchanged += 1
    left = {id(s) for steps in waiting.values() for s in steps}
    return PlanComparison(
        from_plan_id=old.id,
        from_version=old.version,
        to_plan_id=new.id,
        to_version=new.version,
        added=tuple(added),
        removed=tuple(s for s in old.steps if id(s) in left),
        changed=tuple(changed),
        unchanged=unchanged,
        constraints_added=tuple(c for c in new.constraints if c not in old.constraints),
    )


def _key(step: Step) -> StepKey:
    return (step.layer, step.action, step.target.path, step.target.symbol)
