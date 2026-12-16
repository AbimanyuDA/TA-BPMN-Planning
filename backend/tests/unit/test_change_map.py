from datetime import UTC, datetime

from app.plans.change_map import change_map, change_name
from app.plans.models import ChangeRef, Plan, Review, RunInfo, Step, StepTarget, Validation


def step(step_id: str, path: str, layer: str, *change_ids: str) -> Step:
    return Step.model_validate(
        {
            "id": step_id,
            "change_ids": change_ids,
            "layer": layer,
            "action": "MODIFY",
            "target": StepTarget(path=path),
            "title": step_id,
            "description": "d",
            "rationale": "r",
            "evidence": (),
            "code_sketch": None,
            "depends_on": (),
            "acceptance_criteria": (),
            "confidence": 0.8,
            "trust": "inferred",
        }
    )


def plan(steps: tuple[Step, ...], changes: tuple[ChangeRef, ...]) -> Plan:
    return Plan(
        id="p",
        process_id="proc",
        version=1,
        status="complete",
        snapshot_id="s",
        bpmn_from_hash="a",
        bpmn_to_hash="b",
        language="en",
        summary="",
        changes=changes,
        steps=steps,
        checklist_coverage=(),
        review=Review(),
        validation=Validation(),
        run=RunInfo(
            models={},
            prompt_version="planner/1",
            input_tokens=0,
            output_tokens=0,
            calls=0,
            latency_ms=0,
        ),
        created_at=datetime(2026, 12, 2, tzinfo=UTC),
    )


def change(change_id: str, summary: str) -> ChangeRef:
    return ChangeRef(id=change_id, type=change_id.split(":")[0], summary=summary, needs_human=False)


FORM = change("ACTIVITY_ADDED:FORM", 'Added "Isi jatah tiap karyawan" (HRD).')
LOG = change("ACTIVITY_ADDED:LOG", 'Added "Catat riwayat" (Sistem).')
LANE = change("LANE_ADDED:HRD", 'New lane "HRD".')


def test_one_row_per_change_with_steps_and_one_column_per_layer_with_steps() -> None:
    result = change_map(
        plan(
            (
                step("S1", "backend/migrations/000003_quota.up.sql", "db", FORM.id, LOG.id),
                step("S2", "backend/internal/leave/application/service.go", "usecase", FORM.id),
                step("S3", "backend/internal/leave/adapter/postgres/store.go", "db", LOG.id),
                step("S4", "backend/internal/leave/application/service_test.go", "test", FORM.id),
            ),
            (FORM, LANE, LOG),
        )
    )

    assert result.columns == ("database", "backend", "tests")
    assert [(r.change_id, r.steps) for r in result.rows] == [
        (FORM.id, (("S1",), ("S2",), ("S4",))),
        (LOG.id, (("S1",), ("S3",), ())),
    ]


def test_cells_keep_the_order_of_the_steps() -> None:
    result = change_map(
        plan(
            (
                step("S2", "frontend/features/leave/form.tsx", "ui", FORM.id),
                step("S1", "frontend/lib/api.ts", "api", FORM.id),
            ),
            (FORM,),
        )
    )

    assert result.rows[0].steps == (("S2", "S1"),)


def test_a_plan_without_steps_has_an_empty_map() -> None:
    result = change_map(plan((), (FORM, LANE)))

    assert result.columns == () and result.rows == ()


def test_a_row_is_named_after_the_element_in_the_summary() -> None:
    assert change_name('Added "Isi jatah tiap karyawan" (HRD).') == "Isi jatah tiap karyawan"
    assert change_name('New decision "Boleh disimpan?" after "Periksa"') == "Boleh disimpan?"
    assert change_name("Lanes reordered") == "Lanes reordered"
