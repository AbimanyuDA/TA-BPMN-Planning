"""Notices for call activities: a call activity points at another process, so the plan says
where its code is planned, or that the process it points at is only a design so far. Written
from the BPMN and the registered processes alone; no model is asked."""

from collections.abc import Mapping
from dataclasses import dataclass

from app.bpmn.model import BpmnProcess, Element
from app.plans.models import Notice
from app.processes.process_map import ProcessMap

_TEXT = {
    "id": {
        "elsewhere": (
            '"{name}" memanggil proses "{child}" (L{level}). Kodenya direncanakan di proses itu, '
            "bukan di sini."
        ),
        "early": (
            'Rancangan awal: "{name}" memanggil {target}, yang belum ada di proyek ini, jadi '
            "belum ada langkah kode. Proses itu belum dirinci; konfirmasi ke user sebelum "
            "membangun apa pun untuknya."
        ),
        "no_target": (
            'Rancangan awal: "{name}" belum menunjuk proses mana pun (calledElement kosong), jadi '
            "belum ada langkah kode. Konfirmasi ke user proses mana yang dimaksud."
        ),
        "gone": (
            '"{name}" tidak lagi memanggil proses "{child}". Kode proses itu tidak dihapus oleh '
            "plan ini; kalau prosesnya memang dihentikan, rencanakan penghapusannya di proses itu."
        ),
        "manual": (
            '"{name}" adalah manual task, artinya dikerjakan di luar aplikasi, jadi tidak ada '
            "langkah kode. Kalau ternyata harus ada di aplikasi, konfirmasi ke user dulu."
        ),
    },
    "en": {
        "elsewhere": (
            '"{name}" calls the process "{child}" (L{level}). Its code is planned in that '
            "process, not here."
        ),
        "early": (
            'Early design: "{name}" calls {target}, which is not in this project yet, so there '
            "are no code steps. That process is not detailed yet; check with the user before "
            "building anything for it."
        ),
        "no_target": (
            'Early design: "{name}" does not point at a process yet (no calledElement), so there '
            "are no code steps. Check with the user which process is meant."
        ),
        "gone": (
            '"{name}" no longer calls the process "{child}". This plan does not remove that '
            "process's code; if the process is retired, plan its removal there."
        ),
        "manual": (
            '"{name}" is a manual task, done outside the app, so it has no code steps. If it '
            "turns out to belong in the app, check with the user first."
        ),
    },
}


@dataclass(frozen=True)
class Registered:
    process_id: str
    name: str
    level: int | None


def call_notices(
    old: BpmnProcess,
    new: BpmnProcess,
    registered: Mapping[str, Registered],  # by BPMN process id
    language: str,
) -> list[Notice]:
    """From the call activities themselves rather than the changes: a new call activity is often
    folded into a branch or an insertion, and its notice must not depend on that."""
    text = _TEXT.get(language, _TEXT["en"])
    before = {e.id: e for e in old.elements if e.type == "callActivity"}
    after = {e.id: e for e in new.elements if e.type == "callActivity"}
    notices = [_added(e, registered, text) for key, e in after.items() if key not in before]
    known = {e.id for e in old.elements}
    notices += [
        Notice(kind="outside_app", message=text["manual"].format(name=e.name), element=e.id)
        for e in new.elements
        if e.type == "manualTask" and e.id not in known
    ]
    for key, element in before.items():
        child = registered.get(element.called_element or "")
        if key in after or child is None:
            continue
        notices.append(
            Notice(
                kind="no_longer_called",
                message=text["gone"].format(name=element.name, child=child.name),
                element=element.id,
                process_id=child.process_id,
            )
        )
    return notices


def _added(element: Element, registered: Mapping[str, Registered], text: dict[str, str]) -> Notice:
    target = element.called_element
    child = registered.get(target or "")
    if child is not None:
        level = "?" if child.level is None else child.level
        return Notice(
            kind="detailed_elsewhere",
            message=text["elsewhere"].format(name=element.name, child=child.name, level=level),
            element=element.id,
            process_id=child.process_id,
        )
    if target:
        message = text["early"].format(name=element.name, target=target)
    else:
        message = text["no_target"].format(name=element.name)
    return Notice(kind="early_design", message=message, element=element.id)


_MAP_TEXT = {
    "id": {
        "missing": (
            'Rancangan awal: "{element}" di proses "{caller}" memanggil {target}, yang belum ada '
            "di proyek ini, jadi belum ada langkah kode untuknya."
        ),
        "not_called": (
            'Proses "{name}" (L{level}) tidak dipanggil dari level di atasnya. Periksa '
            "calledElement di level atas, atau pindahkan prosesnya ke level yang benar."
        ),
    },
    "en": {
        "missing": (
            'Early design: "{element}" in "{caller}" calls {target}, which is not in this '
            "project yet, so it has no code steps."
        ),
        "not_called": (
            'The process "{name}" (L{level}) is not called from the level above. Check the '
            "calledElement up there, or move the process to the right level."
        ),
    },
}


def map_notices(process_map: ProcessMap, language: str) -> list[Notice]:
    """What the call links say across levels: calls to processes nobody added yet, and processes
    below L0 that nothing calls."""
    text = _MAP_TEXT.get(language, _MAP_TEXT["en"])
    names = {p.id: p.name for p in process_map.processes}
    notices = [
        Notice(
            kind="early_design",
            message=text["missing"].format(
                element=link.element_name,
                caller=names[link.from_process],
                target=link.called_element,
            ),
            element=link.element_id,
            process_id=link.from_process,
        )
        for link in process_map.links
        if link.to_process is None
    ]
    called = {link.to_process for link in process_map.links}
    notices += [
        Notice(
            kind="not_called",
            message=text["not_called"].format(name=p.name, level=p.level),
            process_id=p.id,
        )
        for p in process_map.processes
        if p.level not in (None, 0) and p.id not in called
    ]
    return notices
