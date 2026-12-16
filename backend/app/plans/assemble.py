"""Turns what the planning models returned into plan steps, and checks it against the index.

Deterministic, and the reason a plan can be trusted: a step that changes or deletes code must
point at a file the index has; a new file must not exist yet and must go in a folder the project
already uses; evidence is only ever an excerpt handed to the model. Everything removed is kept in
`Validation.dropped`, so hallucinations can be counted rather than silently fixed.
"""

import math
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath

from app.agents.planner.answers import AnalystAnswer, DraftStep
from app.diff.changes import Change, ChecklistItem
from app.plans.evidence import EvidenceBook, Inventory
from app.plans.models import (
    LAYER_ORDER,
    Action,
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
    by_id = {change.id: change for change in changes}
    order = {change.id: index for index, change in enumerate(changes)}
    accepted: dict[tuple[str, str, str, str | None, str], _Accepted] = {}

    for draft in drafts:
        change_ids = _change_ids(draft, aliases, out)
        if not change_ids or not _text_ok(draft, out):
            continue
        checked = _check_target(draft, inventory, out)
        if checked is None:
            continue
        target, action = checked
        evidence = _evidence(draft, book, out)
        items = _claimed_items(draft, [by_id[c] for c in change_ids], out)
        key = (draft.layer, action, target.path, target.symbol, draft.title.strip().lower())
        if key in accepted:
            # The same step proposed for another change serves both.
            accepted[key] = accepted[key].merged(change_ids, evidence, items)
            continue
        accepted[key] = _Accepted(draft, change_ids, target, action, evidence, items)

    ordered = sorted(
        accepted.values(),
        key=lambda a: (LAYER_ORDER.index(a.draft.layer), min(order[c] for c in a.change_ids)),
    )
    out.steps = _with_dependencies(
        [a.step(f"S{index}") for index, a in enumerate(ordered, start=1)]
    )
    out.coverage = _coverage(changes, analyses, out.steps, frozenset(inventory.files.values()))
    for change in changes:
        if not any(change.id in s.change_ids for s in out.steps) and not any(
            c.status == "not_applicable" for c in out.coverage if c.change_id == change.id
        ):
            out.notes.append(f"No step and no reason given for change {change.id}.")
    return out


@dataclass(frozen=True)
class _Accepted:
    draft: DraftStep
    change_ids: list[str]
    target: StepTarget
    action: Action
    evidence: list[Evidence]
    items: list[str]

    def merged(
        self, change_ids: list[str], evidence: list[Evidence], items: list[str]
    ) -> "_Accepted":
        return replace(
            self,
            change_ids=list(dict.fromkeys([*self.change_ids, *change_ids])),
            evidence=list({e.id: e for e in [*self.evidence, *evidence]}.values()),
            items=list(dict.fromkeys([*self.items, *items])),
        )

    def step(self, step_id: str) -> Step:
        draft = self.draft
        sketch = draft.code_sketch.strip("\n")
        confidence = draft.confidence if math.isfinite(draft.confidence) else 0.0
        return Step(
            id=step_id,
            change_ids=tuple(self.change_ids),
            layer=draft.layer,
            action=self.action,
            target=self.target,
            title=_clip(_one_line(draft.title), 200),
            description=_clip(draft.description, MAX_TEXT),
            rationale=_clip(draft.rationale, MAX_TEXT),
            evidence=tuple(self.evidence),
            code_sketch=CodeSketch(
                language=_language(draft.code_language), content=sketch[:MAX_SKETCH]
            )
            if sketch.strip()
            else None,
            depends_on=(),
            acceptance_criteria=tuple(
                _clip(_one_line(c), 500) for c in draft.acceptance_criteria[:10] if c.strip()
            ),
            confidence=round(min(max(confidence, 0.0), 1.0), 2),
            trust=_trust(self.evidence, self.target.path),
            checklist_items=tuple(self.items),
        )


def _change_ids(draft: DraftStep, aliases: Mapping[str, str], out: Assembly) -> list[str]:
    known = []
    for alias in draft.change_ids:
        change_id = aliases.get(alias.strip().upper())
        if change_id is None:
            out.dropped.append(Dropped(what="item", reason="names no known change", detail=alias))
        else:
            known.append(change_id)
    if not known:
        out.dropped.append(Dropped(what="step", reason="names no known change", detail=draft.title))
    return list(dict.fromkeys(known))


def _text_ok(draft: DraftStep, out: Assembly) -> bool:
    if draft.title.strip() and draft.description.strip():
        return True
    out.dropped.append(
        Dropped(what="step", reason="has no title or description", detail=draft.path)
    )
    return False


def _evidence(draft: DraftStep, book: EvidenceBook, out: Assembly) -> list[Evidence]:
    found = []
    for evidence_id in draft.evidence:
        evidence = book.get(evidence_id)
        if evidence is None:
            out.dropped.append(
                Dropped(what="evidence", reason="id was never given", detail=evidence_id)
            )
        else:
            found.append(evidence)
    return list({e.id: e for e in found}.values())


# Status rules often live in domain code or in database constraints, with no file of their own,
# so a use case or database step may answer a state item too.
_ALSO_ANSWERS: dict[str, frozenset[str]] = {
    "usecase": frozenset({"state"}),
    "db": frozenset({"state"}),
}


def _claimed_items(draft: DraftStep, changes: Sequence[Change], out: Assembly) -> list[str]:
    """Checklist items a step may claim: items of its own changes, in its own layer (or state,
    for use case and database steps)."""
    layers = {draft.layer, *_ALSO_ANSWERS.get(draft.layer, frozenset())}
    allowed = {item.id for change in changes for item in change.checklist if item.layer in layers}
    kept = []
    # Models sometimes put the change in front ("C1 api.endpoint"); the item is the last word.
    for item_id in dict.fromkeys(i.split()[-1] for i in draft.checklist_items if i.strip()):
        if item_id in allowed:
            kept.append(item_id)
        else:
            out.dropped.append(
                Dropped(
                    what="item",
                    reason=f"a {draft.layer} step cannot address this checklist item",
                    detail=item_id,
                )
            )
    return kept


_UNSAFE = re.compile(r"[\x00-\x1f\x7f`*?\"<>|]")


def _check_target(
    draft: DraftStep, inventory: Inventory, out: Assembly
) -> tuple[StepTarget, Action] | None:
    path = _normalised(draft.path)
    if path is None:
        out.dropped.append(Dropped(what="step", reason="not a usable path", detail=draft.path))
        return None
    action: Action = draft.action
    if action in ("MODIFY", "DELETE") and not inventory.has_file(path):
        out.dropped.append(
            Dropped(what="step", reason=f"{action} of a file the index does not have", detail=path)
        )
        return None
    if action == "CREATE" and inventory.has_file(path):
        out.notes.append(f"{path} already exists, so the step to create it modifies it instead.")
        action = "MODIFY"
    if action == "CREATE":
        problem = _create_problem(path, draft.layer, inventory)
        if problem:
            out.dropped.append(Dropped(what="step", reason=problem, detail=path))
            return None
    symbol = _one_line(draft.symbol or "") or None
    if symbol and action != "CREATE" and not inventory.has_symbol(path, symbol):
        out.dropped.append(
            Dropped(
                what="symbol", reason="symbol not found in that file", detail=f"{path}::{symbol}"
            )
        )
        symbol = None
    return StepTarget(path=path, symbol=symbol), action


def _normalised(raw: str) -> str | None:
    """One spelling per file: forward slashes, no `.` or empty segments, relative to the root.
    None for anything that escapes the project or could not be a plain file name."""
    text = raw.strip().replace("\\", "/")
    if not text or _UNSAFE.search(text) or text.endswith("/"):
        return None
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return "/".join(parts)


def _create_problem(path: str, layer: str, inventory: Inventory) -> str | None:
    """Why a new file cannot go where the model put it, if it cannot."""
    pure = PurePosixPath(path)
    folder = str(pure.parent)
    if inventory.has_file(folder) or any(inventory.has_file(str(p)) for p in pure.parents):
        return "new file inside a path that is a file"
    if pure.suffix.lower() not in inventory.layer_extensions(layer):
        return f"new file of a type the {layer} layer does not use"
    folders = inventory.layer_folders(layer)
    # In a folder of this layer, or one new level below one.
    if folder in folders or (
        pure.parent.parent != pure.parent and str(pure.parent.parent) in folders
    ):
        return None
    return f"new file outside the folders the {layer} layer uses"


def _trust(evidence: Sequence[Evidence], target: str) -> Trust:
    """Trust comes from evidence about the file the step changes, not from anything cited."""
    kinds = {e.kind for e in evidence if e.path == target}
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
    changes: Sequence[Change],
    analyses: Mapping[str, AnalystAnswer],
    steps: Sequence[Step],
    layers: Collection[str],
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
            # A step that names no item counts for its layer only when the layer has one item.
            alone = sum(i.layer == item.layer for i in change.checklist) == 1
            by_layer = [
                s.id for s in mine if s.layer == item.layer and not s.checklist_items and alone
            ]
            step_ids = tuple(by_item or by_layer)
            if step_ids:
                coverage.append(_item(change, item, "addressed", step_ids))
            elif item.id in not_needed and item.id not in required_items(change, layers):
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


# What a stack cannot do without (docs/metode-invisible-non-prime.md §6): the synchronisation
# its kind implies and the tests of it. A plan must say how, not that it does not apply.
_STACK_REQUIRED: dict[str, frozenset[str]] = {
    "XOR-AND": frozenset({"state.sync_all", "test.branches"}),
    "XOR-OR": frozenset({"state.sync_chosen", "usecase.choose", "test.combinations"}),
}
_STACK_REQUIRED["AND-OR"] = (
    _STACK_REQUIRED["XOR-AND"]
    | _STACK_REQUIRED["XOR-OR"]
    | frozenset({"state.which_block", "test.blocks"})
)
# When people work in the block, the next step has to wait for them, and in an inclusive block
# somebody has to be able to choose: a screen and a request field for it.
_PEOPLE_REQUIRED: dict[str, frozenset[str]] = {
    "XOR-AND": frozenset({"usecase.after_block"}),
    "XOR-OR": frozenset({"usecase.after_block", "api.choice", "ui.choice"}),
}
_PEOPLE_REQUIRED["AND-OR"] = _PEOPLE_REQUIRED["XOR-AND"] | _PEOPLE_REQUIRED["XOR-OR"]
_STACK_CHANGE_REQUIRED: dict[str, frozenset[str]] = {
    "STACK_DISSOLVED": frozenset({"state.sync_remove"}),
    "STACK_BRANCH_ADDED": frozenset({"state.sync_update"}),
    "STACK_BRANCH_REMOVED": frozenset({"state.sync_update"}),
    "STACK_COMBINED": frozenset({"state.which_block", "test.blocks"}),
}


# The rest of the way to the screen and the tests. A small model ruled these out with "the styles
# there are enough" or "not built yet" (docs/plans/m25-konteks-alur.md), so they are refused as not
# applicable too, as long as the project has the layers they are about.
_CHAIN: dict[str, frozenset[str]] = {
    "user": frozenset(
        {
            "usecase.handler",
            "api.client",
            "api.errors",
            "ui.status_label",
            "style.screen",
            "test.flow",
            "test.ui",
        }
    ),
    "service": frozenset({"test.flow"}),
}
_STACK_CHAIN: dict[str, frozenset[str]] = {
    "XOR-AND": frozenset(
        {
            "usecase.guard",
            "usecase.complete_each",
            "api.parallel",
            "api.client",
            "ui.progress",
            "test.ui",
        }
    ),
    "XOR-OR": frozenset({"state.record_chosen", "api.client", "test.ui"}),
}
_STACK_CHAIN["AND-OR"] = _STACK_CHAIN["XOR-AND"] | _STACK_CHAIN["XOR-OR"]
_SYSTEM_CHAIN = frozenset({"usecase.guard", "usecase.run_all", "api.read", "ui.result", "test.ui"})
# Items about the screen that sit in another layer: without a frontend there is nothing to do.
_NEEDS_UI = frozenset({"api.client", "test.ui"})


def required_items(change: Change, layers: Collection[str] = ()) -> frozenset[str]:
    """Items "not applicable" is refused for. `layers` are the layers the project has code in."""
    chain = {
        item
        for item in _chain(change)
        if (item.split(".")[0] in layers or item.startswith("state."))
        and (item not in _NEEDS_UI or "ui" in layers)
    }
    listed = {item.id for item in change.checklist}
    return _always_required(change) | (chain & listed)


def _chain(change: Change) -> frozenset[str]:
    if change.type in ("STACK_FORMED", "STACK_TYPE_CHANGED"):
        kind = str(change.details.get("to") or change.details.get("stack"))
        system = bool(change.details.get("system_block"))
        items = _SYSTEM_CHAIN if system else _STACK_CHAIN.get(kind, frozenset())
        return items | {"test.existing"}
    if change.type not in ("INSERT_TASK", "ACTIVITY_ADDED"):
        return frozenset()
    return _CHAIN.get(str(change.details.get("variant")), frozenset())


def _always_required(change: Change) -> frozenset[str]:
    if change.type in ("STACK_FORMED", "STACK_TYPE_CHANGED"):
        kind = str(change.details.get("to") or change.details.get("stack"))
        required = _STACK_REQUIRED.get(kind, frozenset())
        if change.details.get("system_block"):
            return required
        return required | _PEOPLE_REQUIRED.get(kind, frozenset())
    if change.type in _STACK_CHANGE_REQUIRED:
        return _STACK_CHANGE_REQUIRED[change.type]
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


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _language(raw: str) -> str:
    """A fence info string: one short word, nothing that could break the Markdown."""
    word = re.sub(r"[^a-z0-9_+-]", "", raw.strip().lower())[:20]
    return word or "text"


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"
