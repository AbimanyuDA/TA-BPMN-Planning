from datetime import UTC, datetime

from app.plans.markdown import render
from app.plans.models import (
    ChangeRef,
    ChecklistCoverage,
    CodeSketch,
    Dropped,
    Plan,
    Review,
    RunInfo,
    Step,
    StepTarget,
    Validation,
)


def plan(**step_overrides: object) -> Plan:
    values: dict[str, object] = {
        "id": "S1",
        "change_ids": ("INSERT_TASK:X",),
        "layer": "db",
        "action": "CREATE",
        "target": StepTarget(path="backend/migrations/000010_budget.up.sql"),
        "title": "Allow the new status",
        "description": "Widen the constraint.",
        "rationale": "The column has a CHECK constraint.",
        "evidence": (),
        "code_sketch": CodeSketch(language="sql", content="ALTER TABLE t ADD CHECK (s IN ('A'));"),
        "depends_on": (),
        "acceptance_criteria": ("The migration runs.",),
        "confidence": 0.9,
        "trust": "inferred",
    }
    values.update(step_overrides)
    return Plan(
        id="p1",
        process_id="proc",
        version=2,
        status="complete",
        snapshot_id="s",
        bpmn_from_hash="a",
        bpmn_to_hash="b",
        language="en",
        summary="Adds a budget check.",
        changes=(
            ChangeRef(
                id="INSERT_TASK:X", type="INSERT_TASK", summary="Inserted it", needs_human=False
            ),
        ),
        steps=(Step.model_validate(values),),
        checklist_coverage=(
            ChecklistCoverage(
                change_id="INSERT_TASK:X",
                item_id="db.schema",
                layer="db",
                text="t",
                status="addressed",
                step_ids=("S1",),
            ),
        ),
        review=Review(),
        validation=Validation(
            dropped=(Dropped(what="step", reason="not a usable path", detail="a`b"),)
        ),
        run=RunInfo(
            models={"planner": "m"},
            prompt_version="planner/3",
            input_tokens=10,
            output_tokens=5,
            calls=2,
            latency_ms=4000,
        ),
        created_at=datetime(2026, 10, 15, 9, 30, tzinfo=UTC),
    )


def test_the_markdown_has_a_stable_shape() -> None:
    text = render(plan(), "Procure-to-Pay")

    assert text.splitlines()[:3] == [
        "# Change plan: Procure-to-Pay",
        "",
        "Version 2 · complete · Created 2026-10-15 09:30 UTC",
    ]
    assert "#### S1. Allow the new status" in text
    assert "**CREATE** `backend/migrations/000010_budget.up.sql` · inferred · 90%" in text
    assert "```sql\nALTER TABLE t ADD CHECK (s IN ('A'));\n```" in text
    assert "- `INSERT_TASK:X` `db.schema`: addressed (S1)" in text
    assert "- step: not a usable path (``a`b``)" in text


def test_model_text_cannot_change_the_document_structure() -> None:
    text = render(
        plan(
            title="Evil\n## Injected heading",
            code_sketch=CodeSketch(language="go\n# x", content="````\n# not a heading\n````"),
            target=StepTarget(path="a`b.go"),
        ),
        "P",
    )

    lines = text.splitlines()
    assert "## Injected heading" not in lines
    assert "#### S1. Evil ## Injected heading" in lines
    fence_open = next(line for line in lines if line.startswith("`````"))
    assert fence_open == "`````gox"
    assert "``a`b.go``" in text
