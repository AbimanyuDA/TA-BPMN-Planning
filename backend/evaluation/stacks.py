"""E1-S and E2-S: stacked branching in the case study, the full system against the ablation.

The answer key is eval/ground_truth/simple-cuti/studi-kasus-stack/kunci.json, written from the
BPMN's meaning (docs/metode-invisible-non-prime.md §4.1 and §5). Each experiment runs twice:

- "full": stack kinds, sides and partners on the τ, stack changes and their checklists;
- "generic": the ablation of §8, where every τ is a generic stack task (no kind, no partner, no
  stack change). Prime tasks and everything else are handled the same in both.

E1-S scores the τ per model at three levels: found (the two gateways), labelled (kind and side
too), and partnered (the τ on the other side of the block). E2-S scores the stack changes per
scenario, as (change type, outer XOR, from, to).
"""

import json
from collections import Counter
from pathlib import Path
from typing import Any

from app.bpmn.activity_graph import ActivityGraph, build_activity_graph, without_stack_labels
from app.bpmn.model import BpmnProcess
from app.bpmn.parser import parse_bpmn
from app.core.config import get_settings
from app.diff.differ import diff_processes
from app.diff.matcher import MatchSettings, StackHandling
from evaluation.metrics import Score, compare, total

KEY = get_settings().eval_root / "simple-cuti" / "studi-kasus-stack"
MODES: tuple[StackHandling, ...] = ("full", "generic")
KINDS = ("XOR-OR", "AND-OR", "XOR-AND")
_BETWEEN_GATEWAYS = ("non_prime", "connector")

Tau = tuple[str, str]  # (from gateway, to gateway)


def load(root: Path = KEY) -> dict[str, Any]:
    key = json.loads((root / "kunci.json").read_text(encoding="utf-8"))
    return {**key, "root": root}


def _process(key: dict[str, Any], path: str) -> BpmnProcess:
    model = parse_bpmn((key["root"] / path).read_bytes())
    return next(p for p in model.processes if p.id == key["proses"])


def _graph(key: dict[str, Any], path: str, mode: StackHandling) -> ActivityGraph:
    graph = build_activity_graph(_process(key, path))
    return without_stack_labels(graph) if mode == "generic" else graph


def _pair(tau_key: str) -> Tau:
    source, target = tau_key.removeprefix("tau:").split(">", 1)
    return source, target


# --- E1-S -------------------------------------------------------------------------------------


def _found(graph: ActivityGraph) -> dict[Tau, dict[str, Any]]:
    """The τ between two gateways, with what the system says about each."""
    found = {}
    for a in graph.activities:
        if a.kind != "invisible" or a.invisible_kind not in _BETWEEN_GATEWAYS:
            continue
        stack = a.stack
        found[_pair(a.key)] = {
            "jenis": stack.kind if stack else None,
            "sisi": stack.side if stack else None,
            "pasangan": _pair(stack.partner) if stack and stack.partner else None,
        }
    return found


def _models(key: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    models = {path: m["tau"] for path, m in key["model"].items()}
    models.update({s["draft"]: s["tau_draft"] for s in key["skenario"]})
    return models


def _e1s_model(expected: list[dict[str, Any]], found: dict[Tau, dict[str, Any]]) -> dict[str, Any]:
    exp_tau = {(t["dari"], t["ke"]) for t in expected}
    exp_label = {(t["dari"], t["ke"], t["jenis"], t["sisi"]) for t in expected}
    got_label = {(*k, v["jenis"], v["sisi"]) for k, v in found.items() if v["jenis"]}
    exp_partner = {(t["dari"], t["ke"], *t["pasangan"]) for t in expected if t["pasangan"]}
    got_partner = {(*k, *v["pasangan"]) for k, v in found.items() if v["pasangan"]}
    per_kind = {
        kind: compare(
            {x for x in exp_label if x[2] == kind}, {x for x in got_label if x[2] == kind}
        )
        for kind in KINDS
    }
    return {
        "tau": compare(exp_tau, set(found)),
        "label": compare(exp_label, got_label),
        "partner": compare(exp_partner, got_partner),
        "per_kind": per_kind,
    }


def run_e1s(key: dict[str, Any]) -> dict[str, Any]:
    models = _models(key)
    per_model: list[dict[str, Any]] = []
    summary: dict[str, dict[str, Any]] = {}
    per_stack: dict[str, dict[str, Any]] = {}
    for mode in MODES:
        scores = {
            path: _e1s_model(exp, _found(_graph(key, path, mode))) for path, exp in models.items()
        }
        for path, s in scores.items():
            per_model.append(
                {
                    "model": path,
                    "mode": mode,
                    **{k: s[k].as_dict() for k in ("tau", "label", "partner")},
                }
            )
        summary[mode] = {
            level: total(s[level] for s in scores.values()).as_dict()
            for level in ("tau", "label", "partner")
        }
        per_stack[mode] = {
            kind: total(s["per_kind"][kind] for s in scores.values()).as_dict() for kind in KINDS
        }
    return {
        "models": len(models),
        "summary": summary,
        "per_stack": per_stack,
        "per_model": per_model,
    }


# --- E2-S -------------------------------------------------------------------------------------

Label = tuple[str, str, str, str]  # (change type, outer XOR, from, to)


def _expected(scenario: dict[str, Any]) -> set[Label]:
    return {
        (p["jenis"], p["gateway"], p.get("dari", ""), p.get("ke", ""))
        for p in scenario["perubahan"]
    }


def _stack_at(key: dict[str, Any]) -> dict[str, str]:
    """The kind of stack each outer XOR has in the case study model, to group results by stack."""
    kinds: dict[str, str] = {}
    for taus in _models(key).values():
        for t in taus:
            if t["sisi"] == "SPLIT":
                kinds.setdefault(t["dari"], t["jenis"])
    return kinds


def _diff(
    key: dict[str, Any], scenario: dict[str, Any], mode: StackHandling
) -> tuple[set[Label], list[str]]:
    result = diff_processes(
        _process(key, scenario["baseline"]),
        _process(key, scenario["draft"]),
        None,
        MatchSettings(stack_handling=mode),
    )
    found: set[Label] = set()
    others: list[str] = []
    for change in result.changes:
        if change.type.startswith("STACK_"):
            d = change.details
            found.add((change.type, str(d["outer"]), str(d.get("from", "")), str(d.get("to", ""))))
        elif change.covered_by is None:
            others.append(change.type)
    return found, others


def run_e2s(key: dict[str, Any]) -> dict[str, Any]:
    stack_at = _stack_at(key)
    scenarios: list[dict[str, Any]] = []
    by_mode: dict[str, list[Score]] = {mode: [] for mode in MODES}
    by_type: dict[str, dict[str, Score]] = {mode: {} for mode in MODES}
    by_stack: dict[str, dict[str, Score]] = {mode: {} for mode in MODES}
    for scenario in key["skenario"]:
        expected = _expected(scenario)
        row: dict[str, Any] = {"id": scenario["id"], "expected": sorted(expected)}
        for mode in MODES:
            found, others = _diff(key, scenario, mode)
            score = compare(expected, found)
            by_mode[mode].append(score)
            for label in expected | found:
                hit = compare({label} & expected, {label} & found)
                for group, name in ((by_type, label[0]), (by_stack, stack_at.get(label[1], "?"))):
                    group[mode][name] = group[mode].get(name, Score()) + hit
            row[mode] = {**score.as_dict(), "found": sorted(found)}
            if mode == "generic":
                row["generic_reports"] = dict(Counter(others))
        scenarios.append(row)
    return {
        "summary": {mode: total(scores).as_dict() for mode, scores in by_mode.items()},
        "per_type": {m: {t: s.as_dict() for t, s in sorted(g.items())} for m, g in by_type.items()},
        "per_stack": {
            m: {k: s.as_dict() for k, s in sorted(g.items())} for m, g in by_stack.items()
        },
        "scenarios": scenarios,
    }
