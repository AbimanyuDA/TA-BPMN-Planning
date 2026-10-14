"""Small plans and steps for tests that do not care about most fields."""

from datetime import UTC, datetime
from typing import Any

from app.plans.models import (
    ChangeRef,
    ChecklistCoverage,
    CodeSketch,
    Plan,
    Review,
    RunInfo,
    Step,
    StepTarget,
    Validation,
)

CHANGE = "INSERT_TASK:CHECK"


def make_step(step_id: str, layer: str, path: str, **overrides: Any) -> Step:
    values: dict[str, Any] = {
        "id": step_id,
        "change_ids": (CHANGE,),
        "layer": layer,
        "action": "MODIFY",
        "target": StepTarget(path=path),
        "title": f"Change {path}",
        "description": "Do the change.",
        "rationale": "The task needs it.",
        "evidence": (),
        "code_sketch": CodeSketch(language="go", content="func A() {}\n"),
        "depends_on": (),
        "acceptance_criteria": ("It works.",),
        "confidence": 0.8,
        "trust": "inferred",
    }
    values.update(overrides)
    return Step.model_validate(values)


def make_plan(steps: tuple[Step, ...] = (), **overrides: Any) -> Plan:
    values: dict[str, Any] = {
        "id": "plan-1",
        "process_id": "proc-1",
        "version": 1,
        "status": "complete",
        "snapshot_id": "snap-1",
        "bpmn_from_hash": "base",
        "bpmn_to_hash": "draft",
        "language": "id",
        "summary": "Menambah pemeriksaan anggaran.",
        "changes": (
            ChangeRef(
                id=CHANGE, type="INSERT_TASK", summary="Inserted Check budget", needs_human=False
            ),
        ),
        "steps": steps,
        "checklist_coverage": (
            ChecklistCoverage(
                change_id=CHANGE,
                item_id="db.schema",
                layer="db",
                text="Store what the task records",
                status="not_applicable",
                reason="Nothing new is stored.",
            ),
        ),
        "review": Review(),
        "validation": Validation(),
        "run": RunInfo(
            models={"planner": "m"},
            prompt_version="planner/3",
            input_tokens=0,
            output_tokens=0,
            calls=0,
            latency_ms=0,
        ),
        "created_at": datetime(2026, 10, 15, 9, 0, tzinfo=UTC),
    }
    values.update(overrides)
    return Plan.model_validate(values)
