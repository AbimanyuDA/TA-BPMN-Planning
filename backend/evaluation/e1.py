"""E1: does the diff detect BPMN changes correctly, and how much does the activity matcher matter?

Every scenario runs under three conditions:
- ids-kept: the modeller edited the diagram, so unchanged elements keep their ids;
- ids-regenerated: the diagram was redrawn, so every element has a new id;
- ids-regenerated-reworded: redrawn, and five task names retyped slightly.
Under the last two, only names can tell which tasks are the same, so exact, Jaro-Winkler and SBERT
matching are compared (as Sungkono et al., GSS 2023, compared string and semantic measures).
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.bpmn.activity_graph import build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.diff.changes import Change
from app.diff.differ import diff_processes
from app.diff.matcher import MatchSettings
from app.diff.similarity import NameScorer
from app.plans.context import top_level
from evaluation.bpmn_edit import BpmnEdit
from evaluation.metrics import Score, compare, total
from evaluation.scenarios import BASELINE, PROCESS_ID, REWORDINGS, SCENARIOS, Label, Scenario

CONDITIONS = ("ids-kept", "ids-regenerated", "ids-regenerated-reworded")


@dataclass(frozen=True)
class CaseResult:
    scenario: str
    condition: str
    matcher: str
    changes: Score
    matching: Score
    ambiguous: int
    expected: frozenset[Label]
    detected: tuple[tuple[str, tuple[str, ...]], ...]  # (type, involved keys) per change
    missed: frozenset[Label]
    extra: tuple[str, ...]  # summaries of detected changes no label explains


def run_case(
    scenario: Scenario,
    condition: str,
    matcher: str,
    scorer: NameScorer | None,
    settings: MatchSettings,
    *,
    person: bool = False,
) -> CaseResult:
    """With `person`, every ambiguous pair is decided correctly, as a careful user would in the
    changes panel, and the diff runs again; `ambiguous` then counts the decisions it took."""
    baseline = BASELINE.read_bytes()
    old = parse_bpmn(baseline).process(PROCESS_ID)
    assert old is not None
    edit = BpmnEdit(baseline, PROCESS_ID)
    scenario.edit(edit)
    expected = set(scenario.expected)
    if condition == "ids-regenerated-reworded":
        for key, name in REWORDINGS.items():
            if _has(edit, key):
                edit.rename(key, name)
                expected.add(("ACTIVITY_RENAMED", key))
    renames = edit.regenerate_ids() if condition != "ids-kept" else {}
    back = {new: old_id for old_id, new in renames.items()}
    new = parse_bpmn(edit.xml()).process(PROCESS_ID)
    assert new is not None

    old_tasks = {a.key for a in build_activity_graph(old).activities if a.kind == "task"}
    new_graph = build_activity_graph(new)
    true_pairs = {(k, renames.get(k, k)) for k in old_tasks if new_graph.has(renames.get(k, k))}

    result = diff_processes(old, new, None, settings, scorer=scorer)
    decisions = len(result.matching.ambiguous)
    confirmed: dict[str, str] = {}
    rejected: list[tuple[str, str]] = []
    while person and result.matching.ambiguous:
        for pair in result.matching.ambiguous:
            if (pair.old_key, pair.new_key) in true_pairs:
                confirmed[pair.old_key] = pair.new_key
            else:
                rejected.append((pair.old_key, pair.new_key))
        result = diff_processes(
            old, new, None, settings, scorer=scorer, confirmed=confirmed, rejected=rejected
        )
        decisions += len(result.matching.ambiguous)
    detected = [(c, {back.get(k, k) for k in _involved(c)}) for c in top_level(result.changes)]
    explains = [
        any(change.type == kind and key in keys for change, keys in detected)
        for kind, key in sorted(expected)
    ]
    useful = [
        any(change.type == kind and key in keys for kind, key in expected)
        for change, keys in detected
    ]
    changes = Score(tp=sum(useful), fp=len(useful) - sum(useful), fn=len(explains) - sum(explains))

    predicted = {(p.old_key, p.new_key) for p in result.matching.pairs if p.old_key in old_tasks}

    return CaseResult(
        scenario=scenario.id,
        condition=condition,
        matcher=matcher,
        changes=changes,
        matching=compare(true_pairs, predicted),
        ambiguous=decisions if person else len(result.matching.ambiguous),
        expected=frozenset(expected),
        detected=tuple((c.type, tuple(sorted(keys))) for c, keys in detected),
        missed=frozenset(
            label for label, ok in zip(sorted(expected), explains, strict=True) if not ok
        ),
        extra=tuple(c.summary for (c, _), ok in zip(detected, useful, strict=True) if not ok),
    )


def run(scorers: Mapping[str, NameScorer | None], settings: MatchSettings) -> dict[str, Any]:
    cases = [
        run_case(scenario, condition, name, scorer, settings)
        for scenario in SCENARIOS
        for condition in CONDITIONS
        for name, scorer in scorers.items()
    ] + [
        run_case(scenario, condition, f"{name} + person", scorer, settings, person=True)
        for scenario in SCENARIOS
        for condition in CONDITIONS[1:]
        for name, scorer in scorers.items()
    ]
    return {"cases": [_case_dict(c) for c in cases], "summary": summarise(cases)}


def summarise(cases: list[CaseResult]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[CaseResult]] = defaultdict(list)
    for case in cases:
        groups[(case.condition, case.matcher)].append(case)
    rows = []
    for (condition, matcher), items in groups.items():
        by_type: dict[str, Score] = defaultdict(Score)
        for case in items:
            for kind, key in case.expected:
                hit = (kind, key) not in case.missed
                by_type[kind] = by_type[kind] + Score(tp=int(hit), fn=int(not hit))
        rows.append(
            {
                "condition": condition,
                "matcher": matcher,
                "changes": total(c.changes for c in items).as_dict(),
                "matching": total(c.matching for c in items).as_dict(),
                "ambiguous_pairs": sum(c.ambiguous for c in items),
                "recall_by_type": {k: v.recall for k, v in sorted(by_type.items())},
            }
        )
    return rows


def _case_dict(case: CaseResult) -> dict[str, Any]:
    return {
        "scenario": case.scenario,
        "condition": case.condition,
        "matcher": case.matcher,
        "changes": case.changes.as_dict(),
        "matching": case.matching.as_dict(),
        "ambiguous_pairs": case.ambiguous,
        "missed": sorted(case.missed),
        "extra": list(case.extra),
    }


def _involved(change: Change) -> set[str]:
    keys = {k for k in (change.old_key, change.new_key) if k}
    for value in change.details.values():
        if isinstance(value, str):
            keys.add(value)
        elif isinstance(value, list | tuple):
            keys |= {v for v in value if isinstance(v, str)}
    return keys


def _has(edit: BpmnEdit, key: str) -> bool:
    try:
        edit._element(key)
    except ValueError:
        return False
    return True
