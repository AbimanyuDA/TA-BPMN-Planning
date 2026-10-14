"""Turns what the planning models returned into plan steps, and checks it against the index.

Deterministic, and the reason a plan can be trusted: a step that changes or deletes code must
point at a file the index has; a new file must not exist yet and must go in a folder the project
already uses; evidence is only ever an excerpt handed to the model. Everything removed is kept in
`Validation.dropped`, so hallucinations can be counted rather than silently fixed.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.agents.planner.answers import AnalystAnswer, DraftStep
from app.diff.changes import Change, ChecklistItem
from app.plans.evidence import EvidenceBook, Inventory
from app.plans.models import (
    LAYER_ORDER,
    ChecklistCoverage,
    CodeSketch,
    CoverageStatus,
    Dropped,
    Evidence,
    Step,
    StepTarget,
    Trust,
)

MAX_TEXT = 4000
MAX_SKETCH = 12000


@dataclass
class Assembly:
    steps: list[Step] = field(default_factory=list)
    coverage: list[ChecklistCoverage] = field(default_factory=list)
    dropped: list[Dropped] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def assemble(
    changes: Sequence[Change],
    aliases: Mapping[str, str],
    analyses: Mapping[str, AnalystAnswer],
    drafts: Sequence[DraftStep],
    inventory: Inventory,
    book: EvidenceBook,
) -> Assembly:
    """`aliases` maps the short ids shown to models (C1) to change ids; `analyses` is keyed by
    change id."""
    out = Assembly()
    order = {change.id: index for index, change in enumerate(changes)}
    accepted: list[tuple[DraftStep, list[str], StepTarget, str, list[Evidence]]] = []
    seen: set[tuple[str, str, str, str | None, str]] = set()

    for draft in drafts:
        change_ids = [
            aliases[a.strip().upper()] for a in draft.change_ids if a.strip().upper() in aliases
        ]
        if not change_ids:
            out.dropped.append(
                Dropped(what="step", reason="names no known change", detail=draft.title)
            )
            continue
        checked = _check_target(draft, inventory, out)
        if checked is None:
            continue
        target, action = checked
        evidence = []
        for evidence_id in draft.evidence:
            found = book.get(evidence_id)
            if found is None:
                out.dropped.append(
                    Dropped(what="evidence", reason="id was never given", detail=evidence_id)
                )
            else:
                evidence.append(found)
        key = (draft.layer, action, target.path, target.symbol, draft.title.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        accepted.append((draft, change_ids, target, action, evidence))

    accepted.sort(
        key=lambda item: (LAYER_ORDER.index(item[0].layer), min(order[c] for c in item[1]))
    )
    for index, (draft, change_ids, target, action, evidence) in enumerate(accepted, start=1):
        out.steps.append(
            Step(
                id=f"S{index}",
                change_ids=tuple(change_ids),
                layer=draft.layer,
                action=action,
                target=target,
                title=_clip(draft.title, 200),
                description=_clip(draft.description, MAX_TEXT),
                rationale=_clip(draft.rationale, MAX_TEXT),
                evidence=tuple(evidence),
                code_sketch=CodeSketch(
                    language=draft.code_language.strip().lower() or "text",
                    content=draft.code_sketch[:MAX_SKETCH],
                )
                if draft.code_sketch.strip()
                else None,
                depends_on=(),
                acceptance_criteria=tuple(_clip(c, 500) for c in draft.acceptance_criteria[:10]),
                confidence=round(min(max(draft.confidence, 0.0), 1.0), 2),
                trust=_trust(evidence),
                checklist_items=tuple(dict.fromkeys(i.strip() for i in draft.checklist_items)),
            )
        )
    out.steps = _with_dependencies(out.steps)
    out.coverage = _coverage(changes, analyses, out.steps)
    for change in changes:
        if not any(change.id in s.change_ids for s in out.steps) and not any(
            c.status == "not_applicable" for c in out.coverage if c.change_id == change.id
        ):
            out.notes.append(f"No step and no reason given for change {change.id}.")
    return out


def _check_target(
    draft: DraftStep, inventory: Inventory, out: Assembly
) -> tuple[StepTarget, str] | None:
    raw = draft.path.strip().replace("\\", "/")
    path = raw.removeprefix("./").lstrip("/")
    if not path or ".." in PurePosixPath(raw).parts:
        out.dropped.append(
            Dropped(what="step", reason="path outside the project", detail=draft.path)
        )
        return None
    action = draft.action
    if action in ("MODIFY", "DELETE") and not inventory.has_file(path):
        out.dropped.append(
            Dropped(what="step", reason=f"{action} of a file the index does not have", detail=path)
        )
        return None
    if action == "CREATE" and inventory.has_file(path):
        out.notes.append(f"{path} already exists, so the step to create it modifies it instead.")
        action = "MODIFY"
    if action == "CREATE" and not _fits_structure(path, inventory):
        out.dropped.append(
            Dropped(what="step", reason="new file outside the project's folders", detail=path)
        )
        return None
    symbol = (draft.symbol or "").strip() or None
    if symbol and action != "CREATE" and not inventory.has_symbol(path, symbol):
        out.dropped.append(
            Dropped(
                what="symbol", reason="symbol not found in that file", detail=f"{path}::{symbol}"
            )
        )
        symbol = None
    return StepTarget(path=path, symbol=symbol), action


def _fits_structure(path: str, inventory: Inventory) -> bool:
    """A new file goes in a folder the project uses, or one level below such a folder."""
    folder = PurePosixPath(path).parent
    return inventory.folder_used(str(folder)) or (
        folder.parent != folder and inventory.folder_used(str(folder.parent))
    )


def _trust(evidence: Sequence[Evidence]) -> Trust:
    kinds = {e.kind for e in evidence}
    if "baseline" in kinds:
        return "confirmed_baseline"
    if "suggested" in kinds:
        return "suggested"
    return "inferred"


def _with_dependencies(steps: list[Step]) -> list[Step]:
    """Within a change, a step depends on the steps of the nearest earlier layer, so data comes
    before logic, logic before endpoints, endpoints before screens. Acyclic by construction."""
    result = []
    for step in steps:
        rank = LAYER_ORDER.index(step.layer)
        earlier = [
            s
            for s in steps
            if LAYER_ORDER.index(s.layer) < rank and set(s.change_ids) & set(step.change_ids)
        ]
        nearest = max((LAYER_ORDER.index(s.layer) for s in earlier), default=None)
        depends = tuple(s.id for s in earlier if LAYER_ORDER.index(s.layer) == nearest)
        result.append(step.model_copy(update={"depends_on": depends}))
    return result


def _coverage(
    changes: Sequence[Change], analyses: Mapping[str, AnalystAnswer], steps: Sequence[Step]
) -> list[ChecklistCoverage]:
    coverage = []
    for change in changes:
        analysis = analyses.get(change.id)
        not_needed = (
            {n.checklist_item.strip(): n.reason for n in analysis.not_applicable}
            if analysis
            else {}
        )
        mine = [s for s in steps if change.id in s.change_ids]
        for item in change.checklist:
            by_item = [s.id for s in mine if item.id in s.checklist_items]
            by_layer = [s.id for s in mine if s.layer == item.layer and not s.checklist_items]
            step_ids = tuple(by_item or by_layer)
            if step_ids:
                coverage.append(_item(change, item, "addressed", step_ids))
            elif item.id in not_needed and item.id not in required_items(change):
                coverage.append(_item(change, item, "not_applicable", reason=not_needed[item.id]))
            else:
                coverage.append(_item(change, item, "missing"))
    return coverage


# Items a change of this kind cannot do without: a step a person performs needs a screen, an
# automated step needs the code that performs it. "Not applicable" is not accepted for these.
_REQUIRED: dict[str, frozenset[str]] = {
    "user": frozenset({"ui.screen", "api.endpoint", "state.transition"}),
    "service": frozenset({"usecase.automation", "state.transition"}),
}


def required_items(change: Change) -> frozenset[str]:
    if change.type not in ("INSERT_TASK", "ACTIVITY_ADDED"):
        return frozenset()
    return _REQUIRED.get(str(change.details.get("variant")), frozenset())


def _item(
    change: Change,
    item: ChecklistItem,
    status: CoverageStatus,
    step_ids: tuple[str, ...] = (),
    reason: str | None = None,
) -> ChecklistCoverage:
    return ChecklistCoverage(
        change_id=change.id,
        item_id=item.id,
        layer=item.layer,
        text=item.text,
        status=status,
        step_ids=step_ids,
        reason=reason,
    )


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"
