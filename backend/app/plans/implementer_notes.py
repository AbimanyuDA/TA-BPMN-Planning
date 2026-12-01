"""What the planner could not settle, written down for whoever turns the plan into code.

Nothing here stops a plan. The planner plans with its best reading and says where that reading may
be wrong; the implementer checks those points, with the user where a business rule is involved.
Both Markdown exports (markdown.py for one plan, handoff.py per service) render these notes the
same way, in the same order: what may change the code most comes first.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.plans.models import Notice, Plan

NoteKind = Literal[
    "unclear_match",
    "unclear_gateway",
    "conflict",
    "finding",
    "missing",
    "question",
    "early_design",
    "no_longer_called",
    "not_called",
    "outside_app",
    "detailed_elsewhere",
]

ORDER: tuple[NoteKind, ...] = (
    "unclear_match",
    "unclear_gateway",
    "conflict",
    "finding",
    "missing",
    "question",
    "early_design",
    "no_longer_called",
    "not_called",
    "outside_app",
    "detailed_elsewhere",
)


@dataclass(frozen=True)
class ImplementerNote:
    kind: NoteKind
    text: str
    process_id: str | None = None  # the other registered process a notice is about


LABELS: dict[str, dict[str, Any]] = {
    "id": {
        "heading": "Catatan untuk implementer",
        "intro": "Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. "
        "Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis "
        "atau perilaku yang belum jelas.",
        "none": "Tidak ada catatan.",
        "for": "untuk",
        "kind": {
            "unclear_match": "Pencocokan belum pasti",
            "unclear_gateway": "Gateway belum jelas",
            "conflict": "Konflik antar-plan",
            "finding": "Temuan review",
            "missing": "Belum ada langkahnya",
            "question": "Perlu dikonfirmasi",
            "early_design": "Rancangan awal",
            "no_longer_called": "Tidak dipanggil lagi",
            "not_called": "Tidak dipanggil",
            "outside_app": "Di luar aplikasi",
            "detailed_elsewhere": "Direncanakan di proses lain",
        },
    },
    "en": {
        "heading": "Notes for the implementer",
        "intro": "The planner did not settle these and used its best reading. Keep them in mind "
        "while writing the code, and check with the user where a business rule or unclear "
        "behaviour is involved.",
        "none": "No notes.",
        "for": "for",
        "kind": {
            "unclear_match": "Uncertain match",
            "unclear_gateway": "Unclear gateway",
            "conflict": "Conflict between plans",
            "finding": "Review finding",
            "missing": "No step yet",
            "question": "To confirm",
            "early_design": "Early design",
            "no_longer_called": "No longer called",
            "not_called": "Not called",
            "outside_app": "Outside the app",
            "detailed_elsewhere": "Planned elsewhere",
        },
    },
}


def labels(language: str) -> dict[str, Any]:
    return LABELS.get(language, LABELS["en"])


def notes_of(plan: Plan, *, elsewhere: bool = True) -> list[ImplementerNote]:
    """Every note of one plan, in ORDER. `elsewhere=False` leaves out "planned in another
    process", for an export that contains that other process's plan anyway."""
    t = labels(plan.language)
    echoes = missing_echoes(plan)
    notes = [
        *notice_notes(n for n in plan.notices if elsewhere or n.kind != "detailed_elsewhere"),
        *(
            ImplementerNote("finding", f.message)
            for f in plan.review.findings
            if f.severity == "high" and f.message not in echoes
        ),
        *(
            ImplementerNote("missing", f"{text} ({t['for']}: {changes})")
            for text, changes in missing_by_text(plan).items()
        ),
        *(ImplementerNote("question", q) for q in plan.open_questions),
    ]
    return sort_notes(notes)


def notice_notes(notices: Sequence[Notice] | Any) -> list[ImplementerNote]:
    return [ImplementerNote(n.kind, n.message, n.process_id) for n in notices]


def sort_notes(notes: Sequence[ImplementerNote]) -> list[ImplementerNote]:
    return sorted(notes, key=lambda n: ORDER.index(n.kind))


def in_notes(plan: Plan, finding_message: str, severity: str) -> bool:
    """True when a review finding is already said in the notes, as itself or as a missing item."""
    return severity == "high" or finding_message in missing_echoes(plan)


def missing_echoes(plan: Plan) -> set[str]:
    """The review findings that only repeat a missing checklist item (the planner's own feedback
    for its fix round, see agents/planner/graph.py `_missing_items`)."""
    return {
        f"Nothing addresses {c.item_id} ({c.text}) for {c.change_id}. Add the step."
        for c in plan.checklist_coverage
        if c.status == "missing"
    }


def missing_by_text(plan: Plan) -> dict[str, str]:
    """Each missing checklist item once, with the BPMN changes it is missing for."""
    summaries = {c.id: c.summary for c in plan.changes}
    grouped: dict[str, list[str]] = {}
    for item in plan.checklist_coverage:
        if item.status == "missing":
            change = summaries.get(item.change_id, item.change_id)
            if change not in grouped.setdefault(item.text, []):
                grouped[item.text].append(change)
    return {text: "; ".join(changes) for text, changes in grouped.items()}
