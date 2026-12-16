"""The plan cites the invisible non-prime task each stack change comes from, so a step can be
traced back to the two BPMN gateways behind it (docs/metode-invisible-non-prime.md §6)."""

from app.plans.handoff import Source, service_files
from app.plans.markdown import render
from app.plans.models import ChangeRef, Plan
from app.plans.stack_source import stack_source
from tests.bpmn_builder import bpmn
from tests.unit.test_differ import diff_xml
from tests.unit.test_plan_handoff import ORIGIN, _step
from tests.unit.test_plan_markdown import plan
from tests.unit.test_stack_changes import long_leave, stack_changes


def ref(old: bytes, new: bytes) -> ChangeRef:
    (change,) = stack_changes(diff_xml(old, new))
    return ChangeRef.of(change)


def test_a_stack_change_keeps_the_gateways_it_comes_from() -> None:
    change = ref(long_leave(None), long_leave("parallelGateway"))

    assert change.details["stack"] == "XOR-AND"
    assert (change.details["outer"], change.details["inner"]) == ("x1", "g1")


def test_a_stack_change_keeps_the_branches_of_each_block_for_the_tau_trace() -> None:
    formed = ref(long_leave(None), long_leave("parallelGateway"))
    retyped = ref(long_leave("parallelGateway"), long_leave("inclusiveGateway"))

    assert sorted(formed.details["parallel_branches"]) == ["Setujui atasan", "Verifikasi HRD"]  # type: ignore[arg-type]
    assert formed.details["chosen_branches"] == []
    assert formed.details["system_block"] is False
    assert sorted(retyped.details["chosen_branches"]) == ["Setujui atasan", "Verifikasi HRD"]  # type: ignore[arg-type]


def test_the_source_names_the_stack_and_its_two_gateways() -> None:
    formed = ref(long_leave(None), long_leave("parallelGateway"))
    retyped = ref(long_leave("parallelGateway"), long_leave("inclusiveGateway"))
    dissolved = ref(long_leave("parallelGateway"), long_leave(None))

    assert stack_source(formed) == "τ XOR-AND x1 → g1"
    assert stack_source(retyped) == "τ XOR-OR x1 → g1"  # the stack it is now
    assert stack_source(dissolved) == "τ XOR-AND x1 → g1"  # the stack that was there


def and_or_xml() -> bytes:
    nodes = [
        ("S", "startEvent", "Mulai"),
        ("x1", "exclusiveGateway", "Jenis penanganan?"),
        ("a1", "parallelGateway", ""),
        ("CUT", "task", "Potong sisa cuti"),
        ("LOG", "task", "Catat riwayat"),
        ("a2", "parallelGateway", ""),
        ("o1", "inclusiveGateway", ""),
        ("MAIL", "task", "Kirim email"),
        ("CAL", "task", "Isi kalender tim"),
        ("o2", "inclusiveGateway", ""),
        ("x2", "exclusiveGateway", ""),
        ("E", "endEvent", "Selesai"),
    ]
    flows = [("S", "x1"), ("x1", "a1"), ("x1", "o1"), ("a1", "CUT"), ("a1", "LOG")]
    flows += [("CUT", "a2"), ("LOG", "a2"), ("o1", "MAIL"), ("o1", "CAL"), ("MAIL", "o2")]
    flows += [("CAL", "o2"), ("a2", "x2"), ("o2", "x2"), ("x2", "E")]
    return bpmn(nodes, flows)


def test_an_and_or_stack_cites_both_of_its_tasks() -> None:
    empty = bpmn([("S", "startEvent", "Mulai"), ("E", "endEvent", "Selesai")], [("S", "E")])

    assert stack_source(ref(empty, and_or_xml())) == "τ AND-OR x1 → a1, τ AND-OR x1 → o1"


def test_other_changes_have_no_source() -> None:
    assert stack_source(plan().changes[0]) is None


def stack_plan() -> Plan:
    change = ref(long_leave(None), long_leave("parallelGateway"))
    step = plan().steps[0].model_copy(update={"change_ids": (change.id,)})
    return plan().model_copy(update={"changes": (change,), "steps": (step,)})


def test_the_plan_markdown_cites_the_source_by_the_change_and_by_its_steps() -> None:
    text = render(stack_plan(), "Pengajuan cuti")

    change = stack_plan().changes[0]
    row = next(line for line in text.splitlines() if line.startswith("| B1 |"))
    assert change.summary.rstrip(".") in row
    assert "| τ XOR-AND x1 → g1 | S1 |" in row
    assert "Source: τ XOR-AND x1 → g1" in text


def test_the_service_export_cites_the_source_by_the_step() -> None:
    source_plan = stack_plan().model_copy(update={"language": "id"})
    step = _step("S1", "backend/internal/leave/application/service.go", "usecase")
    step = step.model_copy(update={"change_ids": source_plan.steps[0].change_ids})
    source_plan = source_plan.model_copy(update={"steps": (step,)})
    files = service_files([Source("Permintaan cuti", "CUTI-L2", 2, source_plan)], ORIGIN)

    summary = source_plan.changes[0].summary
    assert f"- Dari BPMN: {summary} · τ XOR-AND x1 → g1" in files["backend.md"]
