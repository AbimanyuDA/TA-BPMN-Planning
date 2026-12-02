"""The invisible non-prime tasks a process has, as the τ panel shows them: which gateways, which
flows the τ sit on, the branches of each block, and what the code must keep true."""

from pathlib import Path

from app.bpmn.parser import parse_bpmn
from app.bpmn.stack_overview import StackOverview, stack_overview
from tests.bpmn_builder import bpmn
from tests.unit.test_stack_changes import START, long_leave

CASE_MODEL = (
    Path(__file__).parents[3]
    / "eval/ground_truth/simple-cuti/studi-kasus-stack/model/l2-permintaan-cuti-stack.bpmn"
)


def overview(xml: bytes, handling: str = "full") -> StackOverview:
    return stack_overview(parse_bpmn(xml).processes[0], handling)  # type: ignore[arg-type]


def two_blocks() -> bytes:
    """Long leave needs HR and the manager both; short leave one or both of two notices."""
    nodes = [
        *START,
        ("g1", "parallelGateway", ""),
        ("HR", "task", "Verifikasi HRD"),
        ("MG", "task", "Setujui atasan"),
        ("g2", "parallelGateway", ""),
        ("o1", "inclusiveGateway", ""),
        ("EM", "task", "Kabari lewat email"),
        ("CH", "task", "Kabari lewat chat"),
        ("o2", "inclusiveGateway", ""),
        ("x2", "exclusiveGateway", ""),
        ("E", "endEvent", "Selesai"),
    ]
    flows = [("S", "x1"), ("x1", "g1"), ("x1", "o1")]
    flows += [("g1", "HR"), ("g1", "MG"), ("HR", "g2"), ("MG", "g2"), ("g2", "x2")]
    flows += [("o1", "EM"), ("o1", "CH"), ("EM", "o2"), ("CH", "o2"), ("o2", "x2"), ("x2", "E")]
    return bpmn(nodes, flows)


def test_a_parallel_block_behind_a_choice_is_one_xor_and_stack() -> None:
    result = overview(long_leave("parallelGateway"))

    assert result.handling == "full"
    assert result.counts == {"XOR-AND": 1} and result.taus == 2
    (stack,) = result.stacks
    assert stack.kind == "XOR-AND"
    assert (stack.outer.id, stack.outer.name, stack.outer.type) == (
        "x1",
        "Lebih dari 5 hari?",
        "XOR",
    )
    assert [(g.id, g.type) for g in stack.inner] == [("g1", "AND")]
    assert sorted(g.id for g in stack.joins) == ["g2", "x2"]
    assert [(t.side, t.source, t.target, t.flows) for t in stack.taus] == [
        ("SPLIT", "x1", "g1", ["F_x1_g1"]),
        ("JOIN", "g2", "x2", ["F_g2_x2"]),
    ]
    assert sorted((b.id, b.name, b.block) for b in stack.branches) == [
        ("HR", "Verifikasi HRD", "parallel"),
        ("MG", "Setujui atasan", "parallel"),
    ]
    assert stack.parent is None and not stack.system_block


def test_the_obligations_are_the_checklist_the_planner_gets() -> None:
    (stack,) = overview(long_leave("parallelGateway")).stacks

    sync = next(o for o in stack.obligations if o.id == "state.sync_all")
    assert sync.layer == "state"
    assert "Setujui atasan" in sync.text and "Verifikasi HRD" in sync.text


def test_a_multi_choice_block_is_xor_or_with_chosen_branches() -> None:
    (stack,) = overview(long_leave("inclusiveGateway")).stacks

    assert stack.kind == "XOR-OR"
    assert {b.block for b in stack.branches} == {"chosen"}
    assert "state.sync_chosen" in {o.id for o in stack.obligations}


def test_a_parallel_and_a_multi_choice_block_under_one_choice_are_one_and_or_stack() -> None:
    result = overview(two_blocks())

    assert result.counts == {"AND-OR": 1} and result.taus == 4
    (stack,) = result.stacks
    assert stack.kind == "AND-OR"
    assert sorted(g.id for g in stack.inner) == ["g1", "o1"]
    assert sorted(g.id for g in stack.joins) == ["g2", "o2", "x2"]
    assert len(stack.taus) == 4
    blocks = {b.id: b.block for b in stack.branches}
    assert blocks == {"HR": "parallel", "MG": "parallel", "EM": "chosen", "CH": "chosen"}
    ids = {o.id for o in stack.obligations}
    assert {"state.sync_all", "state.sync_chosen", "state.which_block"} <= ids


def test_a_plain_choice_has_no_stack() -> None:
    result = overview(long_leave(None))

    assert result.stacks == [] and result.taus == 0 and result.counts == {}


def test_the_ablation_recognises_no_stack() -> None:
    result = overview(long_leave("parallelGateway"), "generic")

    assert result.handling == "generic"
    assert result.stacks == [] and result.taus == 0


def test_the_case_study_model_has_one_stack_of_each_kind_over_eight_taus() -> None:
    result = overview(CASE_MODEL.read_bytes())

    assert result.counts == {"XOR-AND": 1, "XOR-OR": 1, "AND-OR": 1}
    assert result.taus == 8
    and_or = next(s for s in result.stacks if s.kind == "AND-OR")
    assert and_or.outer.id == "GW-LV-LAMA" and and_or.outer.name == "Lebih dari 5 hari?"
    assert sorted(g.id for g in and_or.inner) == ["GW-LV-PANJANG-SPLIT", "GW-LV-SINGKAT-SPLIT"]
    assert all(t.flows for t in and_or.taus)
