"""Which steps build each BPMN change, layer by layer.

The steps are grouped by layer because that is the order they are built in. This map gives the
other view, from the BPMN: one row per change, one column per layer. A step often serves several
changes (one use case can cover a whole decision), so it is cited in every row it belongs to
instead of being repeated in the step list. The web pages use the same rule
(frontend/src/features/plans/changeMap.ts); keep the two in step."""

import re
from dataclasses import dataclass

from app.plans.models import Plan
from app.plans.services import BUILD_ORDER, Service, service_of

_QUOTED = re.compile(r'"([^"]+)"')


@dataclass(frozen=True)
class ChangeRow:
    change_id: str
    change_type: str
    name: str
    steps: tuple[tuple[str, ...], ...]  # step ids, one tuple per column


@dataclass(frozen=True)
class ChangeMap:
    columns: tuple[Service, ...]
    rows: tuple[ChangeRow, ...]


def change_map(plan: Plan) -> ChangeMap:
    """Changes no step cites are left out: the change list and the checklist show them."""
    layer_of = {s.id: service_of(s.target.path, s.layer) for s in plan.steps}
    columns = tuple(c for c in BUILD_ORDER if c in layer_of.values())
    rows = []
    for change in plan.changes:
        cited = [s.id for s in plan.steps if change.id in s.change_ids]
        if cited:
            cells = tuple(tuple(i for i in cited if layer_of[i] == c) for c in columns)
            rows.append(ChangeRow(change.id, change.type, change_name(change.summary), cells))
    return ChangeMap(columns, tuple(rows))


def change_name(summary: str) -> str:
    """The element a change is about is the first quoted name in its summary."""
    match = _QUOTED.search(summary)
    return match.group(1) if match else summary
