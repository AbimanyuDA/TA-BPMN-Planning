"""The plans made without the graph: what the model reads and how its answer is stored."""

import pytest

from app.plans.models import Evidence
from evaluation import e3s_judge, e3s_plain

_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D">\n'
    '  <bpmn:process id="P" name="Cuti">\n'
    '    <bpmn:startEvent id="S" />\n'
)
_TAIL = "  </bpmn:process>\n</bpmn:definitions>\n"

BEFORE = (
    _HEAD
    + '    <bpmn:userTask id="T1" name="Ajukan cuti" />\n'
    + '    <bpmn:userTask id="T2" name="Setujui" />\n'
    + '    <bpmn:endEvent id="E" />\n'
    + '    <bpmn:sequenceFlow id="F1" sourceRef="S" targetRef="T1" />\n'
    + '    <bpmn:sequenceFlow id="F2" sourceRef="T1" targetRef="T2" />\n'
    + '    <bpmn:sequenceFlow id="F3" sourceRef="T2" targetRef="E" />\n'
    + _TAIL
)
AFTER = (
    _HEAD
    + '    <bpmn:userTask id="T1" name="Ajukan cuti" />\n'
    + '    <bpmn:serviceTask id="T2" name="Setujui otomatis" />\n'
    + '    <bpmn:userTask id="T3" name="Serah terima" />\n'
    + '    <bpmn:endEvent id="E" />\n'
    + '    <bpmn:sequenceFlow id="F1" sourceRef="S" targetRef="T1" />\n'
    + '    <bpmn:sequenceFlow id="F2" sourceRef="T1" targetRef="T3" />\n'
    + '    <bpmn:sequenceFlow id="F4" sourceRef="T3" targetRef="T2" />\n'
    + '    <bpmn:sequenceFlow id="F3" sourceRef="T2" targetRef="E" />\n'
    + '    <bpmn:textAnnotation id="N1"><bpmn:text>Wajib sebelum cuti</bpmn:text>'
    + "</bpmn:textAnnotation>\n"
    + '    <bpmn:association id="A1" sourceRef="T3" targetRef="N1" />\n'
    + _TAIL
)


def test_the_text_view_is_a_unified_diff_of_the_xml() -> None:
    view = e3s_plain.describe("text", BEFORE, AFTER)

    assert view.text.startswith("--- baseline.bpmn\n+++ draft.bpmn")
    assert '+    <bpmn:userTask id="T3" name="Serah terima" />' in view.text
    assert '-    <bpmn:userTask id="T2" name="Setujui" />' in view.text
    assert "Wajib sebelum cuti" in view.text
    assert "<?xml" not in view.text  # far from any change, so not in the context lines
    assert {"Serah terima", "Setujui otomatis", "Wajib sebelum cuti"} <= set(view.terms)


def test_the_element_view_compares_nodes_by_id_without_flows() -> None:
    view = e3s_plain.describe("elements", BEFORE, AFTER)

    assert 'Added: userTask T3 "Serah terima"' in view.text
    assert "notes: Wajib sebelum cuti" in view.text
    assert 'Changed: T2: type userTask -> serviceTask; name "Setujui" -> "Setujui otomatis"' in (
        view.text
    )
    assert "T1" not in view.text  # unchanged
    assert "F4" not in view.text and "sequenceFlow" not in view.text
    assert {"Serah terima", "Setujui otomatis"} <= set(view.terms)


def test_the_prompt_has_the_bpmn_change_but_no_task_text_and_no_checklist() -> None:
    view = e3s_plain.describe("elements", BEFORE, AFTER)
    evidence = [
        Evidence(
            id="E1",
            path="backend/a.go",
            start_line=1,
            end_line=2,
            quote="func A() {}",
            kind="baseline",
            layer="usecase",
        )
    ]
    messages = e3s_plain.messages(
        language="id",
        process="Permintaan cuti",
        layers=("api", "usecase"),
        view=view,
        folders={"api": ["backend/http"], "usecase": ["backend/app"]},
        evidence=evidence,
    )
    system, user = messages[0].content, messages[1].content

    assert "api, usecase" in system and "Indonesian" in system
    assert "checklist" not in (system + user).lower()
    assert "Serah terima" in user and "[E1]" in user and "backend/http" in user
    assert "Process: Permintaan cuti" in user


def test_the_answer_is_stored_in_the_shape_the_judge_reads() -> None:
    step = e3s_plain.PlainStep(
        layer="db",
        action="CREATE",
        path="backend/migrations/000004_handover.up.sql",
        title="Tambah tabel serah terima",
        description="Buat tabel leave_handovers.",
        rationale="Tugas baru Serah terima.",
        code_language="sql",
        code_sketch="CREATE TABLE leave_handovers ();",
        acceptance_criteria=["Tabel ada"],
        confidence=0.8,
    )
    answers = {("db", "state"): e3s_plain.PlainAnswer(steps=[step]), ("test",): None}

    plan = e3s_plain.plan_json(answers, "text", tokens=1200, seconds=3.5)

    assert plan["mode"] == "text" and plan["tokens"] == 1200
    assert [s["id"] for s in plan["steps"]] == ["S1"]
    assert plan["steps"][0]["target"] == {
        "path": "backend/migrations/000004_handover.up.sql",
        "symbol": None,
    }
    assert plan["failed_groups"] == ["test"]
    judged = e3s_judge.messages("15-e3s-serah-terima", plan)[1].content
    assert "S1 [db] CREATE backend/migrations/000004_handover.up.sql" in judged
    assert "# " in e3s_plain.render(plan, "Permintaan cuti")


def test_full_mode_is_tested_against_every_other_mode() -> None:
    rows = [
        {"mode": m, **{k: v for k in e3s_judge.METRICS}}
        for m, v in (("full", 0.9), ("full", 0.8), ("generic", 0.6), ("text", 0.3), ("text", 0.2))
    ]

    tests = e3s_judge.against_full(rows)

    assert set(tests) == {"generic", "text"}
    assert tests["text"]["recall"]["cliffs_delta"] == pytest.approx(1.0)


async def test_the_baselines_read_the_steps_of_the_groups_before_them_too() -> None:
    from evaluation.e3s_plain import PlainAnswer, PlainStep, View, plan_once
    from tests.fakes import ScriptedLLM

    def answer(schema: object, messages: list) -> PlainAnswer:  # type: ignore[type-arg]
        layer = messages[0].content.split("layers (")[1].split(",")[0].split(")")[0]
        step = PlainStep(
            layer=layer,  # type: ignore[arg-type]
            action="MODIFY",
            path="a.go",
            title=f"{layer} step",
            description="d",
            rationale="r",
            code_language="go",
            code_sketch="x",
            confidence=1,
        )
        return PlainAnswer(steps=[step])

    llm = ScriptedLLM(answer)
    await plan_once(llm, "id", "P", View("text", "diff", ()), {}, [])

    prompts = [m[1].content for m in llm.calls]
    assert "db step" not in prompts[0] and "db step" in prompts[1]
    assert all(f"{layer} step" in prompts[3] for layer in ("db", "api", "ui"))
