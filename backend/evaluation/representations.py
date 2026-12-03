"""Why a graph: the fifteen stack scenarios of E2-S read through four representations.

- text: the BPMN XML compared line by line (difflib), as a version control tool would;
- elements: the flow nodes compared by id (added, removed, renamed, type changed), no flows;
- graph_generic: the activity graph with τ but without stack labels (the E2-S ablation);
- graph_tau: the activity graph with labelled τ (the method of this work);
- graph_tau_confirmed: the same, after a person accepts the pairs the system offers as ambiguous
  (a task renamed and redrawn at once can only be paired that way).

Each one is scored on the stack changes of the answer key, as (change type, outer XOR, from, to),
and on how many items it reports. The scenarios are then repeated with every id in the draft
regenerated, as happens when a model is redrawn or exported from another editor, to see which
representation still pairs the two versions.
"""

import difflib
import re
from typing import Any, Literal

from app.bpmn.parser import parse_bpmn
from app.diff.differ import diff_processes
from app.diff.matcher import MatchSettings
from evaluation.metrics import Score, compare, total
from evaluation.stacks import Label, _expected

NAMES = ("text", "elements", "graph_generic", "graph_tau", "graph_tau_confirmed")
_ID = re.compile(r'\bid="([^"]+)"')


def regenerate_ids(xml: str, keep: set[str]) -> tuple[str, dict[str, str]]:
    """Give every id in the file a new value, everywhere it is referenced; names stay."""
    ids = [i for i in dict.fromkeys(_ID.findall(xml)) if i not in keep]
    mapping = {old: f"id_{n:03d}" for n, old in enumerate(ids, 1)}

    def swap(match: re.Match[str]) -> str:
        quote_or_tag, value, end = match.groups()
        return f"{quote_or_tag}{mapping.get(value, value)}{end}"

    renamed = re.sub(r'(="|>)([^"<>\s]+)("|<)', swap, xml)
    return renamed, mapping


def _text_items(base: str, draft: str) -> int:
    lines = difflib.unified_diff(
        [x.strip() for x in base.splitlines()], [x.strip() for x in draft.splitlines()], n=0
    )
    return sum(1 for x in lines if x[:1] in "+-" and not x.startswith(("+++", "---")))


def _element_items(base: Any, draft: Any) -> int:
    old = {e.id: (e.type, e.name) for e in base.elements}
    new = {e.id: (e.type, e.name) for e in draft.elements}
    added, removed = new.keys() - old.keys(), old.keys() - new.keys()
    changed = {i for i in old.keys() & new.keys() if old[i] != new[i]}
    return len(added) + len(removed) + len(changed)


def _graph(
    base: Any,
    draft: Any,
    mode: Literal["full", "generic"],
    back: dict[str, str],
    confirmed: dict[str, str] | None = None,
) -> tuple[set[Label], int, dict[str, str]]:
    result = diff_processes(
        base,
        draft,
        None,
        MatchSettings(stack_handling=mode),
        confirmed=confirmed,
    )
    offers = {a.old_key: a.new_key for a in result.matching.ambiguous}
    found: set[Label] = set()
    reported = 0
    for change in result.changes:
        if change.covered_by is not None:
            continue
        reported += 1
        if change.type.startswith("STACK_"):
            d = change.details
            outer = str(d["outer"])
            found.add(
                (change.type, back.get(outer, outer), str(d.get("from", "")), str(d.get("to", "")))
            )
    return found, reported, offers


def _process(xml: str, process_id: str) -> Any:
    return next(p for p in parse_bpmn(xml.encode()).processes if p.id == process_id)


def _read(key: dict[str, Any], scenario: dict[str, Any]) -> tuple[str, str]:
    root = key["root"]
    return (
        (root / scenario["baseline"]).read_text(encoding="utf-8"),
        (root / scenario["draft"]).read_text(encoding="utf-8"),
    )


def _score(key: dict[str, Any], scenario: dict[str, Any], regenerate: bool) -> dict[str, Any]:
    base_xml, draft_xml = _read(key, scenario)
    back: dict[str, str] = {}
    if regenerate:
        draft_xml, mapping = regenerate_ids(draft_xml, keep={key["proses"]})
        back = {new: old for old, new in mapping.items()}
    base, draft = _process(base_xml, key["proses"]), _process(draft_xml, key["proses"])
    expected = _expected(scenario)
    generic, generic_items, _ = _graph(base, draft, "generic", back)
    tau, tau_items, offers = _graph(base, draft, "full", back)
    decided, decided_items, _ = _graph(base, draft, "full", back, confirmed=offers)
    return {
        "id": scenario["id"],
        "expected": len(expected),
        "text": {"score": compare(expected, set()), "items": _text_items(base_xml, draft_xml)},
        "elements": {"score": compare(expected, set()), "items": _element_items(base, draft)},
        "graph_generic": {"score": compare(expected, generic), "items": generic_items},
        "graph_tau": {"score": compare(expected, tau), "items": tau_items},
        "graph_tau_confirmed": {"score": compare(expected, decided), "items": decided_items},
        "offers": len(offers),
    }


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in NAMES:
        score: Score = total(r[name]["score"] for r in rows)
        out[name] = {**score.as_dict(), "items": sum(r[name]["items"] for r in rows)}
    return out


def _row(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": r["id"],
        "expected": r["expected"],
        "offers": r["offers"],
        **{n: {**r[n]["score"].as_dict(), "items": r[n]["items"]} for n in NAMES},
    }


def run(key: dict[str, Any]) -> dict[str, Any]:
    original = [_score(key, s, regenerate=False) for s in key["skenario"]]
    regenerated = [_score(key, s, regenerate=True) for s in key["skenario"]]
    summary, again = _summary(original), _summary(regenerated)
    return {
        "summary": summary,
        "scenarios": [_row(r) for r in original],
        "regenerated": {
            **again,
            "elements_reported": again["elements"]["items"],
            "elements_reported_original": summary["elements"]["items"],
            "scenarios": [_row(r) for r in regenerated],
        },
    }
