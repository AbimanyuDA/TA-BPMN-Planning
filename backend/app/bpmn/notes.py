"""Text annotations: the notes people write beside a task, a gateway or the whole process.

The supervisor's convention is that special rules ("reject automatically when the request exceeds
the remaining leave") go in notes, in plain words. A note joined to an element by an association
belongs to that element; a note on a sequence flow, on a lane or data object, or joined to nothing
belongs to the process. The line's direction does not matter, and a note drawn outside the pool
(stored in the collaboration) still reaches its element.
"""

from dataclasses import replace

from lxml import etree

from app.bpmn.model import BpmnProcess

_BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"


def _q(name: str) -> str:
    return f"{{{_BPMN}}}{name}"


def with_notes(
    process: BpmnProcess, document: etree._Element, source: etree._Element
) -> BpmnProcess:
    """`source` is the <process> element as written, before any structural projection."""
    texts = {
        a.get("id", ""): " ".join((a.findtext(_q("text")) or "").split())
        for a in document.iter(_q("textAnnotation"))
    }
    texts = {k: v for k, v in texts.items() if k and v}
    if not texts:
        return process
    inside = {n.get("id") for n in source.iter() if n.get("id")}
    element_ids = {e.id for e in process.elements}
    names = {e.id: e.name or e.id for e in process.elements}
    flows = {
        f.get("id", ""): (f.get("sourceRef", ""), f.get("targetRef", ""), f.get("name", ""))
        for f in source.iter(_q("sequenceFlow"))
    }
    other_names = {n.get("id", ""): n.get("name") or n.get("id", "") or "" for n in source.iter()}

    on_element: dict[str, list[str]] = {}
    on_process: list[str] = []
    joined: set[str] = set()
    for association in document.iter(_q("association")):
        ends = (association.get("sourceRef", ""), association.get("targetRef", ""))
        note_id = next((e for e in ends if e in texts), None)
        other = next((e for e in ends if e != note_id), None)
        if note_id is None or other is None or other not in inside:
            continue
        joined.add(note_id)
        text = texts[note_id]
        if other in element_ids:
            on_element.setdefault(other, []).append(text)
        elif other in flows:
            start, end, label = flows[other]
            named = f' "{label}"' if label else ""
            on_process.append(
                f'On the flow{named} from "{names.get(start, start)}" to '
                f'"{names.get(end, end)}": {text}'
            )
        else:
            on_process.append(f'On "{other_names.get(other, other)}": {text}')

    # A loose note belongs to this process when it is drawn inside it, or outside every pool.
    in_process = {a.get("id") for a in source.iter(_q("textAnnotation"))}
    loose = [
        text
        for note_id, text in texts.items()
        if note_id not in joined
        and (note_id in in_process or not _in_any_process(document, note_id))
    ]
    return replace(
        process,
        elements=tuple(
            replace(e, notes=tuple(on_element[e.id])) if e.id in on_element else e
            for e in process.elements
        ),
        notes=(*loose, *on_process),
    )


def _in_any_process(document: etree._Element, note_id: str) -> bool:
    return any(
        a.get("id") == note_id
        for process in document.iter(_q("process"))
        for a in process.iter(_q("textAnnotation"))
    )
