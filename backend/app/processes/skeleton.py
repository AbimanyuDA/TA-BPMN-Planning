"""The baseline of a process that exists only as a design: its start, its end and one flow.

Planned against it, every task of the design is an addition, which is what it is. The ids of the
start and end are the design's own, so they are not reported as added events."""

from xml.sax.saxutils import quoteattr

from app.bpmn.parser import parse_bpmn

_NS = 'xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL"'


def skeleton_of(raw: bytes, bpmn_process_id: str) -> bytes:
    process = parse_bpmn(raw).process(bpmn_process_id)
    if process is None:
        raise ValueError(f"no process {bpmn_process_id} in the design")
    start = next((e for e in process.elements if e.type == "startEvent"), None)
    end = next((e for e in process.elements if e.type == "endEvent"), None)
    start_id, start_name = (start.id, start.name) if start else (f"{process.id}-START", "")
    end_id, end_name = (end.id, end.name) if end else (f"{process.id}-END", "")
    flow = f"{process.id}-SKELETON"
    body = (
        f"<bpmn:startEvent id={quoteattr(start_id)} name={quoteattr(start_name)}>"
        f"<bpmn:outgoing>{flow}</bpmn:outgoing></bpmn:startEvent>"
        f"<bpmn:endEvent id={quoteattr(end_id)} name={quoteattr(end_name)}>"
        f"<bpmn:incoming>{flow}</bpmn:incoming></bpmn:endEvent>"
        f'<bpmn:sequenceFlow id="{flow}" sourceRef={quoteattr(start_id)} '
        f"targetRef={quoteattr(end_id)}/>"
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions {_NS} '
        f'id="DEF-{process.id}-SKELETON" targetNamespace="https://bpmn-change-planner/skeleton">'
        f"<bpmn:process id={quoteattr(process.id)} name={quoteattr(process.name)} "
        f'isExecutable="false">{body}</bpmn:process></bpmn:definitions>'
    ).encode()
