"""The plan as Markdown, rendered from the JSON alone, so the same plan always reads the same."""

import re
from collections.abc import Sequence
from typing import Any

from app.plans.change_map import change_map
from app.plans.implementer_notes import ImplementerNote, in_notes, labels, notes_of
from app.plans.models import LAYER_ORDER, Plan, Step
from app.plans.services import BUILD_ORDER, service_of
from app.plans.stack_source import stack_source

_LABELS: dict[str, dict[str, Any]] = {
    "id": {
        "title": "Rencana perubahan",
        "version": "Versi",
        "status": {"complete": "lengkap", "partial": "sebagian"},
        "created": "Dibuat",
        "summary": "Ringkasan",
        "changes": "Perubahan BPMN",
        "human": "perlu keputusan manusia",
        "steps": "Langkah per lapisan",
        "map": "Peta perubahan ke langkah",
        "map_change": "Perubahan BPMN",
        "service": {
            "database": "Database",
            "backend": "Backend",
            "frontend": "Frontend",
            "tests": "Tests",
        },
        "layer": {
            "db": "Database",
            "state": "State",
            "usecase": "Use case",
            "api": "API",
            "ui": "UI",
            "style": "Style",
            "test": "Test",
        },
        "target": "Target",
        "source": "Sumber",
        "depends": "Bergantung pada",
        "why": "Alasan",
        "evidence": "Bukti",
        "criteria": "Kriteria penerimaan",
        "trust": {
            "confirmed_baseline": "baseline terkonfirmasi",
            "suggested": "saran yang belum dikonfirmasi",
            "inferred": "disimpulkan",
        },
        "coverage": "Cakupan checklist",
        "coverage_status": {
            "addressed": "ditangani",
            "not_applicable": "tidak berlaku",
            "missing": "belum ditangani",
        },
        "assumptions": "Asumsi",
        "risks": "Risiko",
        "review": "Temuan reviewer lain",
        "dropped": "Dibuang oleh validator",
        "run": "Eksekusi",
    },
    "en": {
        "title": "Change plan",
        "version": "Version",
        "status": {"complete": "complete", "partial": "partial"},
        "created": "Created",
        "summary": "Summary",
        "changes": "BPMN changes",
        "human": "needs a human decision",
        "steps": "Steps by layer",
        "map": "Steps for each BPMN change",
        "map_change": "BPMN change",
        "service": {
            "database": "Database",
            "backend": "Backend",
            "frontend": "Frontend",
            "tests": "Tests",
        },
        "layer": {
            "db": "Database",
            "state": "State",
            "usecase": "Use case",
            "api": "API",
            "ui": "UI",
            "style": "Style",
            "test": "Test",
        },
        "target": "Target",
        "source": "Source",
        "depends": "Depends on",
        "why": "Why",
        "evidence": "Evidence",
        "criteria": "Acceptance criteria",
        "trust": {
            "confirmed_baseline": "confirmed baseline",
            "suggested": "unconfirmed suggestion",
            "inferred": "inferred",
        },
        "coverage": "Checklist coverage",
        "coverage_status": {
            "addressed": "addressed",
            "not_applicable": "not applicable",
            "missing": "missing",
        },
        "assumptions": "Assumptions",
        "risks": "Risks",
        "review": "Other review findings",
        "dropped": "Dropped by the validator",
        "run": "Run",
    },
}


def render(plan: Plan, process_name: str) -> str:
    t = _LABELS.get(plan.language, _LABELS["en"])
    out: list[str] = [
        f"# {t['title']}: {process_name}",
        "",
        f"{t['version']} {plan.version} · {t['status'][plan.status]} · "
        f"{t['created']} {plan.created_at:%Y-%m-%d %H:%M} UTC",
        "",
        f"## {t['summary']}",
        "",
        _text(plan.summary),
        "",
        f"## {t['changes']}",
        "",
    ]
    for change in plan.changes:
        flag = f" ({t['human']})" if change.needs_human else ""
        cited = stack_source(change)
        source = f" · {cited}" if cited else ""
        out.append(f"- {_code(change.id)}: {_line(change.summary)}{source}{flag}")
    out += ["", *notes_section(plan), *_change_map(plan, t), f"## {t['steps']}", ""]
    sources = {c.id: cited for c in plan.changes if (cited := stack_source(c))}
    # By service, in the order they are built; within one, by layer.
    for service in BUILD_ORDER:
        steps = [
            s
            for layer in LAYER_ORDER
            for s in plan.steps
            if s.layer == layer and service_of(s.target.path, s.layer) == service
        ]
        if steps:
            out += [f"### {t['service'][service]}", ""]
            for step in steps:
                out += _step(step, t, sources)
    out += [f"## {t['coverage']}", ""]
    for item in plan.checklist_coverage:
        status = t["coverage_status"][item.status]
        detail = ", ".join(item.step_ids) or item.reason or ""
        out.append(
            f"- {_code(item.change_id)} {_code(item.item_id)}: {status}"
            + (f" ({_line(detail)})" if detail else "")
        )
    # Open questions and high findings are in the notes above; they are not repeated here.
    for key, values in (("assumptions", plan.assumptions), ("risks", plan.risks)):
        if values:
            out += ["", f"## {t[key]}", "", *[f"- {v}" for v in values]]
    others = [f for f in plan.review.findings if not in_notes(plan, f.message, f.severity)]
    if others:
        out += ["", f"## {t['review']}", ""]
        for finding in others:
            involved = f" ({', '.join(finding.step_ids)})" if finding.step_ids else ""
            out.append(f"- **{finding.severity}**{involved}: {finding.message}")
    if plan.validation.dropped:
        out += ["", f"## {t['dropped']}", ""]
        out += [f"- {d.what}: {d.reason} ({_code(d.detail)})" for d in plan.validation.dropped]
    run = plan.run
    out += [
        "",
        f"## {t['run']}",
        "",
        f"{', '.join(f'{role}: {model}' for role, model in run.models.items())} · "
        f"prompt {run.prompt_version} · {run.calls} calls · "
        f"{run.input_tokens + run.output_tokens} tokens · {run.latency_ms / 1000:.0f} s",
        "",
    ]
    return "\n".join(out)


def _change_map(plan: Plan, t: dict[str, Any]) -> list[str]:
    """The steps listed again by BPMN change, so a reader can follow one task through the
    layers."""
    found = change_map(plan)
    if not found.rows:
        return []
    header = [t["map_change"], *(t["service"][c] for c in found.columns)]
    out = [f"## {t['map']}", "", _row(header), "|" + "---|" * len(header)]
    for row in found.rows:
        cells = [", ".join(ids) or "-" for ids in row.steps]
        out.append(_row([f"{_cell(row.name)} · {_code(row.change_type)}", *cells]))
    return [*out, ""]


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def notes_section(plan: Plan) -> list[str]:
    """The notes for the implementer, always present so a reader knows there are none."""
    n = labels(plan.language)
    notes = notes_of(plan)
    out = [f"## {n['heading']}", "", n["intro"], ""]
    out += note_lines(notes, n) if notes else [n["none"]]
    return [*out, ""]


def note_lines(notes: Sequence[ImplementerNote], n: dict[str, Any], who: str = "") -> list[str]:
    prefix = f"{_line(who)}: " if who else ""
    return [f"- **{n['kind'][note.kind]}**: {prefix}{_line(note.text)}" for note in notes]


def _step(step: Step, t: dict[str, Any], sources: dict[str, str]) -> list[str]:
    target = _code(step.target.path) + (
        f" · {_code(step.target.symbol)}" if step.target.symbol else ""
    )
    out = [
        f"#### {step.id}. {_line(step.title)}",
        "",
        f"**{step.action}** {target} · {t['trust'][step.trust]} · {step.confidence:.0%}",
        "",
    ]
    cited = [sources[c] for c in step.change_ids if c in sources]
    if cited:
        out += [f"{t['source']}: {'; '.join(cited)}", ""]
    if step.depends_on:
        out += [f"{t['depends']}: {', '.join(step.depends_on)}", ""]
    out += [step.description, "", f"**{t['why']}:** {step.rationale}", ""]
    if step.code_sketch:
        content = step.code_sketch.content.rstrip()
        fence = _fence(content)
        language = re.sub(r"[^A-Za-z0-9_+-]", "", step.code_sketch.language)[:20]
        out += [f"{fence}{language}", content, fence, ""]
    if step.acceptance_criteria:
        out += [f"**{t['criteria']}:**", "", *[f"- {c}" for c in step.acceptance_criteria], ""]
    if step.evidence:
        out += [f"**{t['evidence']}:**", ""]
        out += [
            f"- {_code(f'{e.path}:{e.start_line}-{e.end_line}')} ({e.kind})" for e in step.evidence
        ]
        out.append("")
    return out


# Model text goes into the Markdown as text: a heading, a fence or a list it contains must not
# change the document's structure (the export may feed a later code generation step).


def _line(text: str) -> str:
    """One line, with characters that would start Markdown structure at its beginning escaped."""
    one = " ".join(text.split())
    return re.sub(r"^([#>|*+-]|\d+\.)", r"\\\1", one)


def _cell(text: str) -> str:
    """Text inside a table cell: a pipe would end the cell."""
    return _line(text).replace("|", "\\|")


def _text(text: str) -> str:
    """A paragraph: every line escaped like `_line`, blank lines kept."""
    return "\n".join(_line(line) if line.strip() else "" for line in text.splitlines())


def _code(text: str) -> str:
    """Inline code that no backtick in the text can close early."""
    one = " ".join(text.split())
    longest = max((len(run) for run in re.findall(r"`+", one)), default=0)
    ticks = "`" * (longest + 1)
    pad = " " if one.startswith("`") or one.endswith("`") else ""
    return f"{ticks}{pad}{one}{pad}{ticks}"


def _fence(content: str) -> str:
    longest = max((len(run) for run in re.findall(r"`{3,}", content)), default=2)
    return "`" * max(3, longest + 1)
