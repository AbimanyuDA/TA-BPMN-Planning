"""The plan as Markdown, rendered from the JSON alone, so the same plan always reads the same.

Written for the person who turns the plan into code (docs/plans/m27-plan-markdown-rapi.md): what
to check first, the BPMN changes and the build order fit on one screen, each step is a short card,
and what serves checking the planner (coverage, assumptions, the validator, the run) is folded
into the appendix. Nothing in the plan is left out.
"""

import re
from collections.abc import Sequence
from typing import Any

from app.plans.change_text import change_text
from app.plans.implementer_notes import ImplementerNote, in_notes, labels, notes_of
from app.plans.models import LAYER_ORDER, ChangeRef, Plan, Step
from app.plans.services import BUILD_ORDER, service_of
from app.plans.stack_source import stack_source

# A note this close to an earlier one, by its words, asks the same thing again.
_SAME_NOTE = 0.6
# Below this the step card says how sure the planner was.
_DOUBTFUL = 0.7

_LABELS: dict[str, dict[str, Any]] = {
    "id": {
        "title": "Rencana perubahan",
        "version": "Versi",
        "status": {"complete": "lengkap", "partial": "sebagian"},
        "size": lambda steps, files: f"{steps} langkah di {files} file",
        "created": "dibuat",
        "months": [
            "Januari",
            "Februari",
            "Maret",
            "April",
            "Mei",
            "Juni",
            "Juli",
            "Agustus",
            "September",
            "Oktober",
            "November",
            "Desember",
        ],
        "summary": "Ringkasan",
        "check": "Perhatikan sebelum menulis kode",
        "check_intro": "Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. "
        "Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis "
        "atau perilaku yang belum jelas. Asumsi yang dipakai ada di Lampiran.",
        "check_none": "Tidak ada yang perlu diperhatikan.",
        "changes": "Perubahan BPMN",
        "changes_head": ("#", "Perubahan", "Elemen", "Langkah"),
        "human": "perlu keputusan manusia",
        "order": "Urutan kerja",
        "order_head": ("Langkah", "Lapisan", "Aksi", "File", "Setelah"),
        "steps": "Langkah per lapisan",
        "service": {
            "database": "Database",
            "backend": "Backend",
            "frontend": "Frontend",
            "tests": "Tests",
        },
        "action": {"CREATE": "buat", "MODIFY": "ubah", "DELETE": "hapus"},
        "for": "untuk",
        "source": "Sumber",
        "why": "Alasan",
        "done": "Selesai bila",
        "doubt": lambda pct, trust: f"Perlu dicek: keyakinan planner {pct} ({trust}).",
        "sketch": lambda language, n: f"Sketsa kode ({language}{n} baris)",
        "and_evidence": "dan bukti",
        "evidence": "Bukti",
        "trust": {
            "confirmed_baseline": "baseline terkonfirmasi",
            "suggested": "saran yang belum dikonfirmasi",
            "inferred": "disimpulkan",
        },
        "appendix": "Lampiran",
        "coverage": lambda a, n, m: (
            f"Cakupan daftar periksa: {a} ditangani, {n} tidak berlaku, {m} belum ditangani"
        ),
        "coverage_head": ("Perubahan", "Butir", "Status", "Langkah atau alasan"),
        "coverage_status": {
            "addressed": "ditangani",
            "not_applicable": "tidak berlaku",
            "missing": "belum ditangani",
        },
        "assumptions": "Asumsi",
        "risks": "Risiko",
        "review": "Temuan reviewer lain",
        "checks": "Pemeriksaan otomatis dan eksekusi",
        "dropped": "Dibuang oleh validator",
        "confidence": "Keyakinan planner per langkah",
        "run": "Eksekusi",
        "calls": "panggilan",
        "tokens": "token",
    },
    "en": {
        "title": "Change plan",
        "version": "Version",
        "status": {"complete": "complete", "partial": "partial"},
        "size": lambda steps, files: (
            f"{steps} step{'s' if steps != 1 else ''} in {files} file{'s' if files != 1 else ''}"
        ),
        "created": "created",
        "months": [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ],
        "summary": "Summary",
        "check": "Read before writing code",
        "check_intro": "The planner did not settle these and used its best reading. Keep them in "
        "mind while writing the code, and check with the user where a business rule or unclear "
        "behaviour is involved. The assumptions it made are in the appendix.",
        "check_none": "Nothing to check.",
        "changes": "BPMN changes",
        "changes_head": ("#", "Change", "Element", "Steps"),
        "human": "needs a human decision",
        "order": "Build order",
        "order_head": ("Step", "Layer", "Action", "File", "After"),
        "steps": "Steps by layer",
        "service": {
            "database": "Database",
            "backend": "Backend",
            "frontend": "Frontend",
            "tests": "Tests",
        },
        "action": {"CREATE": "create", "MODIFY": "modify", "DELETE": "delete"},
        "for": "for",
        "source": "Source",
        "why": "Why",
        "done": "Done when",
        "doubt": lambda pct, trust: f"Check this: the planner is {pct} sure ({trust}).",
        "sketch": lambda language, n: f"Code sketch ({language}{n} line{'s' if n != 1 else ''})",
        "and_evidence": "and evidence",
        "evidence": "Evidence",
        "trust": {
            "confirmed_baseline": "confirmed baseline",
            "suggested": "unconfirmed suggestion",
            "inferred": "inferred",
        },
        "appendix": "Appendix",
        "coverage": lambda a, n, m: (
            f"Checklist coverage: {a} addressed, {n} not applicable, {m} missing"
        ),
        "coverage_head": ("Change", "Item", "Status", "Steps or reason"),
        "coverage_status": {
            "addressed": "addressed",
            "not_applicable": "not applicable",
            "missing": "missing",
        },
        "assumptions": "Assumptions",
        "risks": "Risks",
        "review": "Other review findings",
        "checks": "Automatic checks and the run",
        "dropped": "Dropped by the validator",
        "confidence": "How sure the planner is, per step",
        "run": "Run",
        "calls": "calls",
        "tokens": "tokens",
    },
}


def render(plan: Plan, process_name: str) -> str:
    t = _LABELS.get(plan.language, _LABELS["en"])
    numbers = {c.id: f"B{i}" for i, c in enumerate(plan.changes, start=1)}
    steps = _in_build_order(plan.steps)
    out: list[str] = [
        f"# {t['title']}: {process_name}",
        "",
        _header(plan, t),
        "",
        f"## {t['summary']}",
        "",
        _text(plan.summary),
        "",
        *_check_first(plan, t),
        *_changes(plan, t),
    ]
    if steps:
        out += _build_order(plan, steps, t)
    out += [f"## {t['steps']}", ""]
    sources = {c.id: cited for c in plan.changes if (cited := stack_source(c))}
    for service in BUILD_ORDER:
        of_service = [s for s in steps if _service(s) == service]
        if of_service:
            out += [f"### {t['service'][service]}", ""]
            for step in of_service:
                out += _step(step, t, sources, numbers)
    out += _appendix(plan, t, numbers)
    return "\n".join(out)


def _header(plan: Plan, t: dict[str, Any]) -> str:
    files = len({s.target.path for s in plan.steps})
    day = plan.created_at
    created = f"{day.day} {t['months'][day.month - 1]} {day.year}"
    return (
        f"{t['version']} {plan.version} · {t['status'][plan.status]} · "
        f"{t['size'](len(plan.steps), files)} · {t['created']} {created}"
    )


def _check_first(plan: Plan, t: dict[str, Any]) -> list[str]:
    """The implementer notes, with a note that only repeats an earlier one left out."""
    n = labels(plan.language)
    notes = _without_repeats(notes_of(plan))
    out = [f"## {t['check']}", ""]
    out += [t["check_intro"], "", *note_lines(notes, n)] if notes else [t["check_none"]]
    return [*out, ""]


def _without_repeats(notes: Sequence[ImplementerNote]) -> list[ImplementerNote]:
    kept: list[ImplementerNote] = []
    for note in notes:
        words = _words(note.text)
        if all(_overlap(words, _words(k.text)) < _SAME_NOTE for k in kept):
            kept.append(note)
    return kept


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _changes(plan: Plan, t: dict[str, Any]) -> list[str]:
    out = [f"## {t['changes']}", "", _row(t["changes_head"]), _rule(4)]
    for i, change in enumerate(plan.changes, start=1):
        text = change_text(change.summary, plan.language)
        flag = f" ({t['human']})" if change.needs_human else ""
        cited = [s.id for s in plan.steps if change.id in s.change_ids]
        out.append(
            _row(
                [
                    f"B{i}",
                    _cell(text + flag),
                    _cell(_element(change)),
                    _ranges(cited, plan.steps) or "–",
                ]
            )
        )
    return [*out, ""]


def _element(change: ChangeRef) -> str:
    """Where the change is in the BPMN: the τ of a stack, the gateway of a decision, otherwise
    the element the change id names."""
    cited = stack_source(change)
    if cited:
        return cited
    details = change.details
    for key in ("gateway", "element"):
        if isinstance(details.get(key), str):
            return str(details[key])
    key = change.new_key or change.old_key or change.id.split(":", 1)[-1]
    tau = re.fullmatch(r"tau:([^>]+)>(.+)", key)
    return f"τ {tau.group(1)} → {tau.group(2)}" if tau else key


def _build_order(plan: Plan, steps: Sequence[Step], t: dict[str, Any]) -> list[str]:
    out = [f"## {t['order']}", "", _row(t["order_head"]), _rule(5)]
    for step in steps:
        out.append(
            _row(
                [
                    step.id,
                    t["service"][_service(step)],
                    t["action"].get(step.action, step.action.lower()),
                    _code(step.target.path),
                    _ranges(list(step.depends_on), plan.steps) or "–",
                ]
            )
        )
    return [*out, ""]


def _step(
    step: Step, t: dict[str, Any], sources: dict[str, str], numbers: dict[str, str]
) -> list[str]:
    where = [_code(step.target.path)]
    if step.target.symbol:
        where.append(_code(step.target.symbol))
    where.append(t["action"].get(step.action, step.action.lower()))
    serves = [numbers[c] for c in step.change_ids if c in numbers]
    if serves:
        where.append(f"{t['for']} {', '.join(serves)}")
    out = [f"#### {step.id} · {_line(step.title)}", "", " · ".join(where), ""]
    cited = [sources[c] for c in step.change_ids if c in sources]
    if cited:
        out += [f"{t['source']}: {'; '.join(cited)}", ""]
    if step.confidence < _DOUBTFUL:
        out += [t["doubt"](f"{step.confidence:.0%}", t["trust"][step.trust]), ""]
    out += [step.description, "", f"**{t['why']}:** {step.rationale}", ""]
    if step.acceptance_criteria:
        out += [f"**{t['done']}:**", "", *[f"- {c}" for c in step.acceptance_criteria], ""]
    return out + _folded_detail(step, t)


def _folded_detail(step: Step, t: dict[str, Any]) -> list[str]:
    """The code sketch and the evidence, folded: they are there when the reader wants them."""
    if not step.code_sketch and not step.evidence:
        return []
    body: list[str] = []
    if step.code_sketch:
        content = step.code_sketch.content.rstrip()
        fence = _fence(content)
        language = re.sub(r"[^A-Za-z0-9_+-]", "", step.code_sketch.language)[:20]
        lines = len(content.splitlines())
        title = t["sketch"](f"{language}, " if language else "", lines)
        if step.evidence:
            title = f"{title} {t['and_evidence']}"
        body += [f"{fence}{language}", content, fence, ""]
    else:
        title = t["evidence"]
    if step.evidence:
        body += [f"{t['evidence']}:", ""]
        body += [
            f"- {_code(f'{e.path}:{e.start_line}-{e.end_line}')} ({e.kind})" for e in step.evidence
        ]
        body.append("")
    return _details(title, body)


def _appendix(plan: Plan, t: dict[str, Any], numbers: dict[str, str]) -> list[str]:
    out = [f"## {t['appendix']}", ""]
    coverage = plan.checklist_coverage
    if coverage:
        count = {s: sum(1 for c in coverage if c.status == s) for s in t["coverage_status"]}
        rows = [_row(t["coverage_head"]), _rule(4)]
        for item in coverage:
            detail = ", ".join(item.step_ids) or item.reason or ""
            rows.append(
                _row(
                    [
                        numbers.get(item.change_id, _code(item.change_id)),
                        _code(item.item_id),
                        t["coverage_status"][item.status],
                        _cell(detail) or "–",
                    ]
                )
            )
        title = t["coverage"](count["addressed"], count["not_applicable"], count["missing"])
        out += _details(title, [*rows, ""])
    for key, values in (("assumptions", plan.assumptions), ("risks", plan.risks)):
        if values:
            out += _details(f"{t[key]} ({len(values)})", [*[f"- {v}" for v in values], ""])
    # High findings and open questions are in the notes at the top; they are not repeated here.
    others = [f for f in plan.review.findings if not in_notes(plan, f.message, f.severity)]
    if others:
        lines = []
        for finding in others:
            involved = f" ({', '.join(finding.step_ids)})" if finding.step_ids else ""
            lines.append(f"- **{finding.severity}**{involved}: {finding.message}")
        out += _details(f"{t['review']} ({len(others)})", [*lines, ""])
    out += _details(t["checks"], _checks(plan, t))
    return out


def _checks(plan: Plan, t: dict[str, Any]) -> list[str]:
    out: list[str] = []
    if plan.validation.dropped:
        out += [f"{t['dropped']}:", ""]
        out += [f"- {d.what}: {d.reason} ({_code(d.detail)})" for d in plan.validation.dropped]
        out.append("")
    if plan.steps:
        sure = ", ".join(f"{s.id} {s.confidence:.0%} ({t['trust'][s.trust]})" for s in plan.steps)
        out += [f"{t['confidence']}: {sure}", ""]
    run = plan.run
    out += [
        f"{t['run']}: {', '.join(f'{role}: {model}' for role, model in run.models.items())} · "
        f"prompt {run.prompt_version} · {run.calls} {t['calls']} · "
        f"{run.input_tokens + run.output_tokens} {t['tokens']} · {run.latency_ms / 1000:.0f} s",
        "",
    ]
    return out


def _details(summary: str, body: Sequence[str]) -> list[str]:
    """A folded block. The blank line after the summary lets the body render as Markdown."""
    return [f"<details><summary>{summary}</summary>", "", *body, "</details>", ""]


def _in_build_order(steps: Sequence[Step]) -> list[Step]:
    """By layer group in the order they are built; within one, by layer, then as planned."""
    return [
        s
        for service in BUILD_ORDER
        for layer in LAYER_ORDER
        for s in steps
        if s.layer == layer and _service(s) == service
    ]


def _service(step: Step) -> str:
    return service_of(step.target.path, step.layer)


def _ranges(ids: Sequence[str], steps: Sequence[Step]) -> str:
    """Step ids in plan order, three or more in a row written as a range: S1–S4, S7."""
    position = {s.id: i for i, s in enumerate(steps)}
    known = sorted({i for i in ids if i in position}, key=position.__getitem__)
    unknown = [i for i in ids if i not in position]
    runs: list[list[str]] = []
    for step_id in known:
        if runs and position[step_id] == position[runs[-1][-1]] + 1:
            runs[-1].append(step_id)
        else:
            runs.append([step_id])
    parts = [f"{r[0]}–{r[-1]}" if len(r) >= 3 else ", ".join(r) for r in runs]
    return ", ".join([*parts, *unknown])


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _rule(columns: int) -> str:
    return "|" + "---|" * columns


def note_lines(notes: Sequence[ImplementerNote], n: dict[str, Any], who: str = "") -> list[str]:
    prefix = f"{_line(who)}: " if who else ""
    return [f"- **{n['kind'][note.kind]}**: {prefix}{_line(note.text)}" for note in notes]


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
