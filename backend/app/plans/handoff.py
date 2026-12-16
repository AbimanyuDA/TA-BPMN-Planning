"""Plans as Markdown split by layer (database, backend, frontend, tests), for whoever builds the
change next, a person or a program.

The format is a contract (docs/plan-markdown-format.md): a README and one file per layer, in
build order, every file a heading, every step a heading under it with an id unique across the
export. Everything comes from the stored plans; nothing is asked of a model here."""

import io
import json
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.plans.implementer_notes import labels, notes_of, notice_notes, sort_notes
from app.plans.markdown import _code, _fence, _line, _text, note_lines
from app.plans.models import LAYER_ORDER, Notice, Plan, Step
from app.plans.services import BUILD_ORDER, Service, service_of
from app.plans.stack_source import stack_source

FORMAT = "bpmn-change-plan/service-v1"
_MIGRATION_NUMBER = re.compile(r"(?:^|/)migrations?/(\d+)_")


@dataclass(frozen=True)
class Source:
    process_name: str
    process_code: str  # the BPMN process id; prefixes step ids so they are unique
    level: int | None
    plan: Plan


@dataclass(frozen=True)
class Origin:
    project: str
    title: str  # "Project plan v2", "Plan v3: Tetapkan jatah tahunan"
    created_at: datetime
    language: str
    notices: tuple[Notice, ...] = ()  # the project's own: conflicts, call links


_L: dict[str, dict[str, Any]] = {
    "id": {
        "service": {
            "database": "Database",
            "backend": "Backend",
            "frontend": "Frontend",
            "tests": "Tests",
        },
        "action": {"CREATE": "baru", "MODIFY": "ubah", "DELETE": "hapus"},
        "intro": "Rencana ini dipecah per lapisan. Kerjakan berurutan: database, backend, "
        "frontend, lalu tests. Setiap langkah punya id `<ID proses BPMN>/<id langkah>`.",
        "service_intro": "Bagian {service} dari {title}: {count} file. Baca catatan untuk "
        "implementer dulu bila ada.",
        "table": "| Lapisan | File | Isi |",
        "files": "File",
        "processes": "Proses",
        "process": "Proses",
        "from_bpmn": "Dari BPMN",
        "layer": "Layer",
        "symbol": "Simbol",
        "depends": "Bergantung pada",
        "why": "Alasan",
        "criteria": "Kriteria selesai",
        "evidence": "Bukti",
        "plan": "plan v{version}, {steps} langkah",
        "changes": "Perubahan BPMN",
        "count": lambda created, changed, removed: ", ".join(
            p
            for p in (
                created and f"{created} baru",
                changed and f"{changed} diubah",
                removed and f"{removed} dihapus",
            )
            if p
        ),
    },
    "en": {
        "service": {
            "database": "Database",
            "backend": "Backend",
            "frontend": "Frontend",
            "tests": "Tests",
        },
        "action": {"CREATE": "create", "MODIFY": "modify", "DELETE": "delete"},
        "intro": "This plan is split by layer. Build in order: database, backend, frontend, "
        "then tests. Every step has the id `<BPMN process id>/<step id>`.",
        "service_intro": "The {service} part of {title}: {count} files. Read the notes for the "
        "implementer first when there are any.",
        "table": "| Layer | Files | What |",
        "files": "Files",
        "processes": "Processes",
        "process": "Process",
        "from_bpmn": "From the BPMN",
        "layer": "Layer",
        "symbol": "Symbol",
        "depends": "Depends on",
        "why": "Why",
        "criteria": "Done when",
        "evidence": "Evidence",
        "plan": "plan v{version}, {steps} steps",
        "changes": "BPMN changes",
        "count": lambda created, changed, removed: ", ".join(
            p
            for p in (
                created and f"{created} new",
                changed and f"{changed} changed",
                removed and f"{removed} removed",
            )
            if p
        ),
    },
}
_FRONT_ACTION = {"CREATE": "create", "MODIFY": "modify", "DELETE": "delete"}
_RANK = {"CREATE": 3, "DELETE": 2, "MODIFY": 1}


@dataclass(frozen=True)
class _Entry:
    source: Source
    step: Step

    @property
    def uid(self) -> str:
        return f"{self.source.process_code}/{self.step.id}"


@dataclass(frozen=True)
class _File:
    path: str
    action: str
    entries: tuple[_Entry, ...]


def _by_service(sources: Sequence[Source]) -> dict[Service, list[_File]]:
    grouped: dict[Service, dict[str, list[_Entry]]] = {s: {} for s in BUILD_ORDER}
    for source in sources:
        for step in source.plan.steps:
            service = service_of(step.target.path, step.layer)
            grouped[service].setdefault(step.target.path, []).append(_Entry(source, step))
    result: dict[Service, list[_File]] = {}
    for service, files in grouped.items():
        if not files:
            continue
        ordered = sorted(
            files.items(),
            key=lambda kv: (min(LAYER_ORDER.index(e.step.layer) for e in kv[1]), kv[0]),
        )
        result[service] = [
            _File(
                path, max((e.step.action for e in entries), key=_RANK.__getitem__), tuple(entries)
            )
            for path, entries in ordered
        ]
    return result


def service_files(sources: Sequence[Source], origin: Origin) -> dict[str, str]:
    """README.md and one Markdown file per service with steps, in build order."""
    t = _L.get(origin.language, _L["en"])
    services = _by_service(sources)
    files = {"README.md": _readme(sources, origin, services, t)}
    for service, entries in services.items():
        files[f"{service}.md"] = _service_file(service, entries, sources, origin, t)
    return files


def combined(sources: Sequence[Source], origin: Origin) -> str:
    """Everything in one Markdown file: the README, then one section per service."""
    t = _L.get(origin.language, _L["en"])
    services = _by_service(sources)
    out = [_readme(sources, origin, services, t, links=False).rstrip(), ""]
    for service, entries in services.items():
        out += [f"## {t['service'][service]}", "", *_file_sections(entries, t)]
    return "\n".join(out).rstrip() + "\n"


def export_zip(sources: Sequence[Source], origin: Origin) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in service_files(sources, origin).items():
            info = zipfile.ZipInfo(name, date_time=origin.created_at.timetuple()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    return buffer.getvalue()


# --- README --------------------------------------------------------------------------------------


def _readme(
    sources: Sequence[Source],
    origin: Origin,
    services: dict[Service, list[_File]],
    t: dict[str, Any],
    *,
    links: bool = True,
) -> str:
    out = [f"# {_line(origin.title)}: {_line(origin.project)}", "", t["intro"], "", t["table"]]
    out.append("|---|---|---|")
    for service, files in services.items():
        name = f"[{service}.md]({service}.md)" if links else t["service"][service]
        counts = [sum(f.action == a for f in files) for a in ("CREATE", "MODIFY", "DELETE")]
        noun = "file" if len(files) == 1 or origin.language == "id" else "files"
        out.append(f"| {name} | {len(files)} {noun} | {t['count'](*counts)} |")
    n = labels(origin.language)
    items = _notes(origin.notices, sources, n)
    out += ["", f"## {n['heading']}", "", n["intro"], "", *(items or [n["none"]])]
    out += ["", f"## {t['processes']}", ""]
    for source in sources:
        plan = source.plan
        level = f"L{source.level}, " if source.level is not None else ""
        out.append(f"### {_line(source.process_name)} ({level}{_code(source.process_code)})")
        out += ["", t["plan"].format(version=plan.version, steps=len(plan.steps)), ""]
        out += [_text(plan.summary), ""]
        if plan.changes:
            out += [f"{t['changes']}:", ""]
            out += [f"- {_line(c.summary)}" for c in plan.changes]
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def _notes(project: Sequence[Notice], sources: Sequence[Source], n: dict[str, Any]) -> list[str]:
    """The project's own notices (conflicts, call links), then each process's notes. A plan's
    "planned elsewhere" is left out: the other process's plan is in this export."""
    out = note_lines(sort_notes(notice_notes(project)), n)
    for source in sources:
        out += note_lines(notes_of(source.plan, elsewhere=False), n, source.process_name)
    return out


# --- one service ---------------------------------------------------------------------------------


def _service_file(
    service: Service,
    files: list[_File],
    sources: Sequence[Source],
    origin: Origin,
    t: dict[str, Any],
) -> str:
    front = [
        "---",
        f"format: {json.dumps(FORMAT)}",
        f"service: {json.dumps(service)}",
        f"project: {json.dumps(origin.project)}",
        f"source: {json.dumps(origin.title)}",
        f"created: {json.dumps(origin.created_at.isoformat())}",
        f"language: {json.dumps(origin.language)}",
        "files:",
    ]
    for f in files:
        front += [
            f"  - path: {json.dumps(f.path)}",
            f"    action: {json.dumps(_FRONT_ACTION[f.action])}",
            f"    steps: {json.dumps([e.uid for e in f.entries])}",
        ]
    front.append("---")
    involved = {e.source.process_code for f in files for e in f.entries}
    n = labels(origin.language)
    notes = _notes(
        [notice for notice in origin.notices if _concerns(notice, files)],
        [s for s in sources if s.process_code in involved],
        n,
    )
    out = [
        *front,
        "",
        f"# {t['service'][service]}: {_line(origin.project)}",
        "",
        t["service_intro"].format(
            service=t["service"][service], title=_line(origin.title), count=len(files)
        ),
        "",
    ]
    if notes:
        out += [f"## {n['heading']}", "", n["intro"], "", *notes, ""]
    out += [f"## {t['files']}", "", *_file_sections(files, t)]
    return "\n".join(out).rstrip() + "\n"


def _concerns(notice: Notice, files: list[_File]) -> bool:
    """A project notice belongs in a service file when it names one of its files or migrations."""
    for f in files:
        name = f.path.rsplit("/", 1)[-1]
        number = _MIGRATION_NUMBER.search(f.path)
        if f.path in notice.message or name in notice.message:
            return True
        if number and number.group(1) in notice.message:
            return True
    return False


def _file_sections(files: list[_File], t: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for index, f in enumerate(files, start=1):
        out += [f"### {index}. {_code(f.path)} · {t['action'][f.action]}", ""]
        for entry in f.entries:
            out += _step(entry, t)
    return out


def _step(entry: _Entry, t: dict[str, Any]) -> list[str]:
    step, source = entry.step, entry.source
    changes = {c.id: c for c in source.plan.changes}
    level = f" (L{source.level})" if source.level is not None else ""
    out = [f"#### {entry.uid} · {_line(step.title)}", ""]
    out.append(f"- {t['process']}: {_line(source.process_name)}{level}")
    for change_id in step.change_ids:
        if change_id in changes:
            cited = stack_source(changes[change_id])
            tau = f" · {cited}" if cited else ""
            out.append(f"- {t['from_bpmn']}: {_line(changes[change_id].summary)}{tau}")
    symbol = f" · {t['symbol']}: {_code(step.target.symbol)}" if step.target.symbol else ""
    out.append(f"- {t['layer']}: {step.layer}{symbol}")
    if step.depends_on:
        depends = ", ".join(f"{source.process_code}/{d}" for d in step.depends_on)
        out.append(f"- {t['depends']}: {depends}")
    out += ["", _text(step.description), "", f"**{t['why']}:** {_line(step.rationale)}", ""]
    if step.code_sketch:
        content = step.code_sketch.content.rstrip()
        fence = _fence(content)
        language = re.sub(r"[^A-Za-z0-9_+-]", "", step.code_sketch.language)[:20]
        out += [f"{fence}{language}", content, fence, ""]
    if step.acceptance_criteria:
        out += [f"**{t['criteria']}:**", ""]
        out += [f"- {_line(c)}" for c in step.acceptance_criteria]
        out.append("")
    if step.evidence:
        places = ", ".join(
            f"{_code(f'{e.path}:{e.start_line}-{e.end_line}')} ({e.kind})" for e in step.evidence
        )
        out += [f"**{t['evidence']}:** {places}", ""]
    return out
