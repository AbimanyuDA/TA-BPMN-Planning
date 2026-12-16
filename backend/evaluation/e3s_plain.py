"""E3-S without the graph: plans a model writes when it reads the BPMN change directly.

The baselines for "why a graph" at the level of the plan (docs/plans/m23-plan-tanpa-graf.md):
- text (R1): the unified diff of the baseline and draft BPMN XML;
- elements (R2): the flow nodes compared by id, with their notes, and no flows.

Each gets the same planner model, the process's mapping links, the tables that code touches,
hybrid search hits for the names in the change, and the folders per layer, then writes the steps
for one group of layers per call, as the planner does. No activity graph, no τ, no change list,
no checklist, no analyst and no review. The task text of the scenario is not shown, as it is not
shown to the planner either.

Plans are written next to the full and generic ones as `<representation>-<n>.json`, in the shape
the judge reads, so e3s-judge and e3s-score take them as two more modes.
"""

import difflib
import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.planner.answers import ActionName, LayerName
from app.agents.planner.graph import GROUPS, MAX_EVIDENCE_PER_GROUP
from app.agents.planner.prompts import (
    _DATA_RULE,
    DETAIL_RULE,
    PURPOSE_RULE,
    _evidence,
    _folders,
    _language,
    _messages,
    written_lines,
)
from app.bpmn.model import BpmnDocument, Element
from app.bpmn.parser import parse_bpmn
from app.core.config import Settings
from app.graphstore.driver import GraphStore
from app.llm.base import LLM, LLMFailed, Message, Usage
from app.plans.evidence import (
    MAX_PROCESS_LINKS,
    EvidenceBook,
    Inventory,
    _from_hit,
    linked,
    nearby,
)
from app.plans.models import Evidence, PlanLayer
from app.plans.service import _all_links
from evaluation import wiring
from evaluation.e3s import _draft, plan_path
from evaluation.runlock import exclusive

Representation = Literal["text", "elements"]
REPRESENTATIONS: tuple[Representation, ...] = ("text", "elements")
SEARCH_HITS_PER_LAYER = 3
_NAME = re.compile(r'\bname="([^"]+)"')
_NOTE = re.compile(r"<(?:\w+:)?text>([^<]+)</(?:\w+:)?text>")


@dataclass(frozen=True)
class View:
    """The BPMN change as one representation shows it, and the names to search the code for."""

    representation: Representation
    text: str
    terms: tuple[str, ...]


def describe(representation: Representation, before: str, after: str) -> View:
    if representation == "text":
        return _text_view(before, after)
    return _element_view(before, after)


def _text_view(before: str, after: str) -> View:
    lines = list(
        difflib.unified_diff(
            before.splitlines(),
            after.splitlines(),
            "baseline.bpmn",
            "draft.bpmn",
            n=3,
            lineterm="",
        )
    )
    changed = [x for x in lines if x[:1] in "+-" and not x.startswith(("+++", "---"))]
    terms = [t for line in changed for t in (*_NAME.findall(line), *_NOTE.findall(line))]
    return View("text", "\n".join(lines), _unique(terms))


def _elements(document: BpmnDocument) -> dict[str, Element]:
    return {e.id: e for p in document.processes for e in p.elements}


def _process_notes(document: BpmnDocument) -> set[str]:
    return {n for p in document.processes for n in p.notes}


def _node(e: Element) -> str:
    lane = f" (lane: {e.lane})" if e.lane else ""
    notes = f" notes: {' | '.join(e.notes)}" if e.notes else ""
    return f'{e.type} {e.id} "{e.name}"{lane}{notes}'


def _changes(a: Element, b: Element) -> list[str]:
    parts = []
    if a.type != b.type:
        parts.append(f"type {a.type} -> {b.type}")
    if a.name != b.name:
        parts.append(f'name "{a.name}" -> "{b.name}"')
    if a.lane != b.lane:
        parts.append(f"lane {a.lane} -> {b.lane}")
    if a.notes != b.notes:
        parts.append(f"notes {' | '.join(a.notes) or '-'} -> {' | '.join(b.notes) or '-'}")
    return parts


def _element_view(before: str, after: str) -> View:
    old_doc, new_doc = parse_bpmn(before.encode()), parse_bpmn(after.encode())
    old, new = _elements(old_doc), _elements(new_doc)
    lines: list[str] = []
    terms: list[str] = []
    for key in [k for k in new if k not in old]:
        lines.append(f"Added: {_node(new[key])}")
        terms += [new[key].name, *new[key].notes]
    for key in [k for k in old if k not in new]:
        lines.append(f"Removed: {_node(old[key])}")
        terms.append(old[key].name)
    for key in [k for k in old if k in new]:
        parts = _changes(old[key], new[key])
        if parts:
            lines.append(f"Changed: {key}: {'; '.join(parts)}")
            terms += [new[key].name, *new[key].notes]
    old_notes, new_notes = _process_notes(old_doc), _process_notes(new_doc)
    lines += [f"Process note added: {n}" for n in sorted(new_notes - old_notes)]
    lines += [f"Process note removed: {n}" for n in sorted(old_notes - new_notes)]
    terms += sorted(new_notes - old_notes)
    return View("elements", "\n".join(lines) or "(no element changed)", _unique(terms))


def _unique(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v.strip() for v in values if v.strip()))


# --- the model call -----------------------------------------------------------------------------


class PlainStep(BaseModel):
    layer: LayerName
    action: ActionName
    path: str
    symbol: str | None = None
    title: str = Field(description="Imperative, specific: what this step does.")
    description: str = Field(description="What to do, precisely enough to implement.")
    rationale: str = Field(description="Why, tied to the BPMN change and the evidence.")
    evidence: list[str] = Field(default_factory=list)
    code_language: str = Field(description="Language of the sketch, such as go, tsx, sql, css.")
    code_sketch: str = Field(description="The code to add or the change to make, as code.")
    acceptance_criteria: list[str] = Field(default_factory=list)
    confidence: float = Field(description="0 to 1.")


class PlainAnswer(BaseModel):
    steps: list[PlainStep] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


SYSTEM = f"""\
You write the implementation steps for one group of layers ({{layers}}) of a change plan.

A business process modelled in BPMN has changed. You get how the BPMN changed, code excerpts from
the project that implements the process, and the folders the project uses. Work out what the
software has to do differently, then write one step per file and purpose. Each step must:
- target an exact path: an existing file from the evidence for MODIFY or DELETE, or a new file in
  one of the listed folders for CREATE;
- follow the conventions of the closest exemplar: naming, error handling, structure, imports;
- include a code sketch that a developer could paste and finish: real code in the project's
  language, not pseudo-code, and only the part that changes, in at most about 30 lines. When the
  same pattern repeats (another field, another test case), show it once and name the others;
- cite evidence ids and give testable acceptance criteria.
Schema changes always go in a new migration named after the latest one; never change an existing
migration, it has already run. A new status or enum value needs every place that limits it
updated: the CHECK constraint or enum type (in that new migration) and any type or constant list
in code.
Implement only the rules the BPMN states. Leave out a rule you would have to invent (a limit, a
status, an extra check) and name it in risks as a question for the BPMN instead.
{PURPOSE_RULE}
{DETAIL_RULE}
Do not write steps for layers outside your group. Never invent ids, paths or function names.
{_DATA_RULE}
Write all prose in {{language}}. Code, identifiers and comments in code stay in English.
"""

_INTRO = {
    "text": "How the BPMN changed (unified diff of the BPMN XML, baseline to draft):",
    "elements": "How the BPMN changed (flow nodes compared by id; flows are not compared):",
}


def messages(
    *,
    language: str,
    process: str,
    layers: Sequence[PlanLayer],
    view: View,
    folders: Mapping[str, list[str]],
    evidence: Sequence[Evidence],
    written: Sequence[PlainStep] = (),
) -> list[Message]:
    lines = [f"Process: {process}", "", _INTRO[view.representation], view.text]
    lines += [*written_lines(written), ""]
    lines += _folders({k: v for k, v in folders.items() if k in layers})
    lines += ["", "Evidence:", *_evidence(evidence)]
    system = SYSTEM.format(language=_language(language), layers=", ".join(layers))
    return _messages(system, lines)


def plan_json(
    answers: Mapping[tuple[PlanLayer, ...], PlainAnswer | None],
    representation: Representation,
    tokens: int,
    seconds: float,
) -> dict[str, Any]:
    """The steps of every group in plan order, numbered S1, S2, ..., with the fields the judge
    reads. A group whose call failed is named, so a short plan can be told from a failed one."""
    steps: list[dict[str, Any]] = []
    risks: list[str] = []
    for group in GROUPS:
        answer = answers.get(group)
        if answer is None:
            continue
        risks += answer.risks
        for step in answer.steps:
            data = step.model_dump(exclude={"path", "symbol"})
            target = {"path": step.path, "symbol": step.symbol}
            steps.append({"id": f"S{len(steps) + 1}", "target": target, **data})
    failed = ["+".join(g) for g in GROUPS if g in answers and answers[g] is None]
    return {
        "mode": representation,
        "steps": steps,
        "risks": risks,
        "failed_groups": failed,
        "tokens": tokens,
        "seconds": seconds,
    }


def render(plan: dict[str, Any], process: str) -> str:
    out = [f"# {process}: rencana tanpa graf ({plan['mode']})", ""]
    for s in plan["steps"]:
        target = s["target"]["path"] + (
            f" · {s['target']['symbol']}" if s["target"]["symbol"] else ""
        )
        out += [f"## {s['id']} [{s['layer']}] {s['action']} {target}", "", s["title"], ""]
        out += [s["description"], ""]
        out += [f"- {c}" for c in s["acceptance_criteria"]]
        out += ["", f"```{s['code_language']}", s["code_sketch"], "```", ""]
    if plan["risks"]:
        out += ["## Risiko", "", *[f"- {r}" for r in plan["risks"]], ""]
    return "\n".join(out)


# --- the run ------------------------------------------------------------------------------------


async def _evidence_for(
    services: wiring.Services, process_id: str, snapshot_id: str, terms: Sequence[str]
) -> list[Evidence]:
    """The mapping links of every task, the tables their code touches, and per layer the best
    search hits for the names in the change, then the same files beside them the planner gets.
    Nothing here follows the graph."""
    book = EvidenceBook()
    reader = services.reader
    links = _all_links(await services.mapping.view(process_id))
    usable = [x for x in links if x.location and x.status != "rejected" and not x.stale]
    found = await linked(usable[:MAX_PROCESS_LINKS], reader, snapshot_id, book)
    places = [(x.location.path, x.location.start_line) for x in links if x.location]
    found += [book.add(_from_hit(hit, "graph")) for hit in await reader.tables(snapshot_id, places)]
    query = " ".join(terms)
    for layer in (layer for group in GROUPS for layer in group):
        hits = await reader.search(snapshot_id, query, layer, SEARCH_HITS_PER_LAYER)
        found += [book.add(_from_hit(hit, "exemplar")) for hit in hits]
    files, _ = await services.code.inventory(snapshot_id)
    found += await nearby(Inventory(files, frozenset()), reader, snapshot_id, book)
    return list({e.id: e for e in found}.values())


def _for_group(evidence: Sequence[Evidence], group: Sequence[str]) -> list[Evidence]:
    return [e for e in evidence if e.layer in group][:MAX_EVIDENCE_PER_GROUP]


async def plan_once(
    llm: LLM,
    language: str,
    process: str,
    view: View,
    folders: Mapping[str, list[str]],
    evidence: Sequence[Evidence],
) -> tuple[dict[tuple[PlanLayer, ...], PlainAnswer | None], Usage]:
    """One call per layer group, in layer order, each reading the steps before it, as the planner
    does."""
    answers: dict[tuple[PlanLayer, ...], PlainAnswer | None] = {}
    usage = Usage()
    for group in GROUPS:
        prompt = messages(
            language=language,
            process=process,
            layers=group,
            view=view,
            folders=folders,
            evidence=_for_group(evidence, group),
            written=[step for answer in answers.values() if answer for step in answer.steps],
        )
        try:
            reply = await llm.structured(PlainAnswer, prompt)
        except LLMFailed as exc:
            answers[group], usage = None, usage + exc.usage
            continue
        answers[group], usage = reply.value, usage + reply.usage
    return answers, usage


def _write(path: Path, plan: dict[str, Any], process: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    path.with_suffix(".md").write_text(render(plan, process), encoding="utf-8")


async def run(
    settings: Settings,
    graph: GraphStore,
    process_id: str,
    scenarios: Sequence[str],
    representations: Sequence[Representation],
    repeats: int,
    iteration: str = "",
) -> list[dict[str, Any]]:
    services = wiring.build(settings, graph)
    with exclusive(process_id):
        return await _run(
            settings, services, process_id, scenarios, representations, repeats, iteration
        )


async def _run(
    settings: Settings,
    services: wiring.Services,
    process_id: str,
    scenarios: Sequence[str],
    representations: Sequence[Representation],
    repeats: int,
    iteration: str,
) -> list[dict[str, Any]]:
    processes = services.processes
    process = await processes.get(process_id)
    previous = await processes.xml(process_id, "draft") if process.draft else None
    snapshot = await services.code.current(process.project_id)
    if snapshot is None:
        raise RuntimeError("Index the project's code first.")
    files, _ = await services.code.inventory(snapshot.id)
    inventory = wiring.inventory(files)
    llm = services.models().planner
    done: list[dict[str, Any]] = []
    try:
        for scenario in scenarios:
            await processes.save_draft(process_id, _draft(scenario))
            before = await processes.xml(process_id, "baseline")
            # The scenario's own draft, not the process's: that one is shared with other runs.
            after = _draft(scenario)
            for representation in representations:
                view = describe(representation, before, after)
                evidence: list[Evidence] | None = None
                for attempt in range(1, repeats + 1):
                    path = plan_path(scenario, representation, attempt, iteration)  # type: ignore[arg-type]
                    if path.exists():
                        continue
                    evidence = evidence or await _evidence_for(
                        services, process_id, snapshot.id, view.terms
                    )
                    started = time.monotonic()
                    answers, usage = await plan_once(
                        llm, settings.plan_language, process.name, view, inventory, evidence
                    )
                    seconds = round(time.monotonic() - started, 1)
                    tokens = usage.input_tokens + usage.output_tokens
                    plan = plan_json(answers, representation, tokens, seconds)
                    _write(path, plan, process.name)
                    row = {
                        "scenario": scenario,
                        "mode": representation,
                        "attempt": attempt,
                        "steps": len(plan["steps"]),
                        "failed_groups": plan["failed_groups"],
                        "tokens": tokens,
                        "seconds": seconds,
                    }
                    done.append(row)
                    print(json.dumps(row), flush=True)
    finally:
        if previous is not None:
            await processes.save_draft(process_id, previous)
        else:
            await processes.discard_draft(process_id)
    return done
