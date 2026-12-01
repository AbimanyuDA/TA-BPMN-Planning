"""How a project's processes call each other: L0 calls L1, L1 calls L2, and so on.

The link is the BPMN one: a callActivity whose calledElement is another process's id. File and
folder names only help people; two registered processes with the same id (an old copy and the
current one) resolve to the one that has a level, then to the newest.
"""

from collections.abc import Sequence

from pydantic import BaseModel

from app.bpmn.model import BpmnProcess
from app.processes.models import Process


class CallLink(BaseModel):
    from_process: str
    element_id: str
    element_name: str
    called_element: str
    to_process: str | None  # None: no registered process defines it yet


class ProcessMap(BaseModel):
    processes: list[Process]
    links: list[CallLink]


def build_map(entries: Sequence[tuple[Process, BpmnProcess | None]]) -> ProcessMap:
    by_bpmn_id: dict[str, Process] = {}
    for process, _ in sorted(entries, key=lambda e: (e[0].level is not None, e[0].created_at)):
        by_bpmn_id[process.bpmn_process_id] = process  # later entries win: on a level, newest
    links = [
        CallLink(
            from_process=process.id,
            element_id=element.id,
            element_name=element.name or element.id,
            called_element=element.called_element,
            to_process=target.id if (target := by_bpmn_id.get(element.called_element)) else None,
        )
        for process, bpmn in entries
        if bpmn is not None
        for element in bpmn.elements
        if element.called_element
    ]
    return ProcessMap(processes=[p for p, _ in entries], links=links)
