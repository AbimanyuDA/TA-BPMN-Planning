"""Notes that changed: a rule written, reworded or crossed out, while the drawing stays the same.

Notes are compared by their text, not by the annotation's id, so moving or redrawing a note is
no change. Task notes are compared for matched tasks (atomic changes); gateway notes for gateways
present in both versions; process notes for the process as a whole.
"""

from collections.abc import Sequence

from app.bpmn.model import BpmnProcess
from app.diff.changes import Change


def _quoted(texts: Sequence[str]) -> str:
    return "; ".join(f'"{t}"' for t in texts)


def note_change(
    *,
    subject: str,
    on: str,
    before: Sequence[str],
    after: Sequence[str],
    old_key: str | None,
    new_key: str | None,
    element: str | None,
) -> Change | None:
    """`subject` is the id part of the change id, `on` how the summary names it."""
    if list(before) == list(after):
        return None
    if not before:
        summary = f"New note on {on}: {_quoted(after)}"
    elif not after:
        summary = f"Removed the note on {on}: {_quoted(before)}"
    else:
        summary = f"Changed the note on {on}: {_quoted(before)} is now {_quoted(after)}"
    details: dict[str, object] = {"on": on, "from": list(before), "to": list(after)}
    if element is not None:
        details = {"element": element, **details}
    return Change(
        id=f"NOTE_CHANGED:{subject}",
        type="NOTE_CHANGED",
        category="node",
        summary=summary,
        old_key=old_key,
        new_key=new_key,
        details=details,
    )


def gateway_and_process_notes(old: BpmnProcess, new: BpmnProcess) -> list[Change]:
    changes = []
    old_gateways = {e.id: e for e in old.elements if e.kind == "gateway"}
    for gateway in (e for e in new.elements if e.kind == "gateway"):
        before = old_gateways.get(gateway.id)
        if before is None:
            continue  # a new gateway brings its notes along with the decision
        change = note_change(
            subject=gateway.id,
            on=f'the decision "{gateway.name}"' if gateway.name else "a gateway",
            before=before.notes,
            after=gateway.notes,
            old_key=None,
            new_key=None,
            element=gateway.id,
        )
        if change:
            changes.append(change)
    process_change = note_change(
        subject="process",
        on="the process",
        before=old.notes,
        after=new.notes,
        old_key=None,
        new_key=None,
        element=None,
    )
    return [*changes, *([process_change] if process_change else [])]
