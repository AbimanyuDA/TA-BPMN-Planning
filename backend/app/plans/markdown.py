"""The plan as Markdown, rendered from the JSON alone, so the same plan always reads the same."""

import re
from typing import Any

from app.plans.models import LAYER_ORDER, Plan, Step

_LABELS: dict[str, dict[str, Any]] = {
    "id": {
        "title": "Rencana perubahan",
        "version": "Versi",
        "status": {"complete": "lengkap", "partial": "sebagian"},
        "created": "Dibuat",
        "summary": "Ringkasan",
        "changes": "Perubahan BPMN",
        "human": "perlu keputusan manusia",
        "steps": "Langkah",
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
        "questions": "Pertanyaan terbuka",
        "risks": "Risiko",
        "review": "Temuan reviewer",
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
        "steps": "Steps",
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
        "questions": "Open questions",
        "risks": "Risks",
        "review": "Review findings",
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
        out.append(f"- {_code(change.id)}: {_line(change.summary)}{flag}")
    out += ["", f"## {t['steps']}", ""]
    for layer in LAYER_ORDER:
        steps = [s for s in plan.steps if s.layer == layer]
        if steps:
            out += [f"### {t['layer'][layer]}", ""]
            for step in steps:
                out += _step(step, t)
    out += [f"## {t['coverage']}", ""]
    for item in plan.checklist_coverage:
        status = t["coverage_status"][item.status]
        detail = ", ".join(item.step_ids) or item.reason or ""
        out.append(
            f"- {_code(item.change_id)} {_code(item.item_id)}: {status}"
            + (f" ({_line(detail)})" if detail else "")
        )
    for key, values in (
        ("assumptions", plan.assumptions),
        ("questions", plan.open_questions),
        ("risks", plan.risks),
    ):
        if values:
            out += ["", f"## {t[key]}", "", *[f"- {v}" for v in values]]
    if plan.review.findings:
        out += ["", f"## {t['review']}", ""]
        for finding in plan.review.findings:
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


def _step(step: Step, t: dict[str, Any]) -> list[str]:
    target = _code(step.target.path) + (
        f" · {_code(step.target.symbol)}" if step.target.symbol else ""
    )
    out = [
        f"#### {step.id}. {_line(step.title)}",
        "",
        f"**{step.action}** {target} · {t['trust'][step.trust]} · {step.confidence:.0%}",
        "",
    ]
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
