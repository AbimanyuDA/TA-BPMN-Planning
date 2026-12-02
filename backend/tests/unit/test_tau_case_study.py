"""The small τ case study (eval/ground_truth/simple-cuti/studi-kasus-tau): four drafts of the
Simple-Cuti L2 that add the same task to the approved branch, joined by an AND block, an OR block,
both kinds under one choice, or in sequence. The answer key is written by hand; the planner has to
tell the kinds apart, and the ablation must not."""

import json
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any, Literal

import pytest

from app.bpmn.model import BpmnProcess
from app.bpmn.parser import parse_bpmn
from app.bpmn.stack_overview import StackInfo, stack_overview
from app.diff.differ import DiffResult, diff_processes
from app.rules.templates import checklist_for
from tests.unit.test_differ import SETTINGS
from tests.unit.test_matcher import FakeEmbedder

CASE = Path(__file__).parents[3] / "eval/ground_truth/simple-cuti/studi-kasus-tau"


@cache
def key() -> dict[str, Any]:
    return json.loads((CASE / "kunci.json").read_text())  # type: ignore[no-any-return]


def drafts() -> list[dict[str, Any]]:
    return key()["drafts"]  # type: ignore[no-any-return]


def process(path: str) -> BpmnProcess:
    return parse_bpmn((CASE / path).read_bytes()).processes[0]


def diff(draft: dict[str, Any], handling: Literal["full", "generic"] = "full") -> DiffResult:
    settings = replace(SETTINGS, stack_handling=handling)
    return diff_processes(
        process(key()["baseline"]), process(draft["draft"]), FakeEmbedder(), settings
    )


def by_id() -> dict[str, dict[str, Any]]:
    return {d["id"]: d for d in drafts()}


def blocks(stack: StackInfo) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for branch in stack.branches:
        found[branch.block] = sorted([*found.get(branch.block, []), branch.id])
    return found


@pytest.fixture(params=[d["id"] for d in drafts()])
def draft(request: pytest.FixtureRequest) -> dict[str, Any]:
    return by_id()[request.param]


def test_the_baseline_is_simple_cuti_as_it_is_with_no_tau() -> None:
    assert stack_overview(process(key()["baseline"])).taus == 0


def test_each_draft_has_the_tau_and_stacks_of_the_key(draft: dict[str, Any]) -> None:
    result = stack_overview(process(draft["draft"]))

    assert result.taus == len(draft["tau"])
    found = [(s.kind, s.outer.id, blocks(s)) for s in result.stacks]
    expected = [
        (s["jenis"], s["xor"], {block: sorted(ids) for block, ids in s["cabang"].items()})
        for s in draft["stack"]
    ]
    assert found == expected


def test_each_draft_gives_the_stack_changes_and_checklist_of_the_key(
    draft: dict[str, Any],
) -> None:
    changes = [c for c in diff(draft).changes if c.type.startswith("STACK_")]

    assert [(c.type, c.details["outer"], c.details["stack"]) for c in changes] == [
        (p["jenis"], p["gateway"], p["stack"]) for p in draft["perubahan"]
    ]
    for change, expected in zip(changes, draft["perubahan"], strict=True):
        assert [item.id for item in checklist_for(change)] == expected["checklist"]


def test_without_tau_handling_no_draft_has_a_stack_change(draft: dict[str, Any]) -> None:
    assert not [c for c in diff(draft, "generic").changes if c.type.startswith("STACK_")]
    assert stack_overview(process(draft["draft"]), "generic").stacks == []


def test_the_xor_and_and_xor_or_drafts_differ_only_in_the_gateway_type() -> None:
    and_draft = process(by_id()["1-xor-and"]["draft"])
    or_draft = process(by_id()["2-xor-or"]["draft"])

    def shape(p: BpmnProcess) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        nodes = sorted((e.id, e.name) for e in p.elements)
        return nodes, sorted((f.source, f.target) for f in p.flows)

    assert shape(and_draft) == shape(or_draft)
    types = {e.id: e.type for e in and_draft.elements}, {e.id: e.type for e in or_draft.elements}
    assert {i for i in types[0] if types[0][i] != types[1][i]} == {
        "GW-LV-SETUJU-SPLIT",
        "GW-LV-SETUJU-JOIN",
    }


def test_the_xor_and_and_xor_or_drafts_get_different_obligations() -> None:
    def obligations(draft_id: str) -> set[str]:
        (stack,) = stack_overview(process(by_id()[draft_id]["draft"])).stacks
        return {o.id for o in stack.obligations}

    assert "state.sync_all" in obligations("1-xor-and") - obligations("2-xor-or")
    assert "state.sync_chosen" in obligations("2-xor-or") - obligations("1-xor-and")
