from datetime import UTC, datetime

from app.plans.markdown import render
from app.plans.models import (
    ChangeRef,
    ChecklistCoverage,
    CodeSketch,
    Dropped,
    Finding,
    Notice,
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


def test_notes_for_the_implementer_come_before_the_steps_and_say_each_point_once() -> None:
    noted = plan().model_copy(
        update={
            "open_questions": ("Can HR set a quota for last year?",),
            "review": Review(
                findings=(
                    Finding(severity="high", message="The quota table is never read."),
                    Finding(severity="low", message="Name the migration after the table."),
                )
            ),
            "notices": (
                Notice(kind="detailed_elsewhere", message="Detailed in Lihat sisa cuti (L3)."),
                Notice(
                    kind="unclear_gateway",
                    message="Gateway G1 has no single reading.",
                    element="G1",
                ),
            ),
        }
    )

    text = render(noted, "Tetapkan jatah")

    notes_at = text.index("## Notes for the implementer")
    assert notes_at < text.index("## Steps by layer")
    assert "check with the user" in text[notes_at:]
    gateway = text.index("**Unclear gateway**: Gateway G1")
    finding = text.index("**Review finding**: The quota table is never read.")
    question = text.index("**To confirm**: Can HR set a quota for last year?")
    elsewhere = text.index("**Planned elsewhere**: Detailed in Lihat sisa cuti")
    assert gateway < finding < question < elsewhere
    # Said once, in the notes; only the low finding stays under the review section.
    assert text.count("Can HR set a quota for last year?") == 1
    assert text.count("The quota table is never read.") == 1
    assert "## Open questions" not in text
    assert "## Other review findings\n\n- **low**: Name the migration after the table." in text


def test_a_plan_without_notes_says_so() -> None:
    text = render(plan(), "P")

    assert "## Notes for the implementer" in text
    assert "No notes." in text


def test_the_change_map_comes_right_before_the_steps() -> None:
    named = plan().model_copy(
        update={
            "changes": (
                ChangeRef(
                    id="INSERT_TASK:X",
                    type="INSERT_TASK",
                    summary='Inserted "Check | budget" before "Pay".',
                    needs_human=False,
                ),
            )
        }
    )

    text = render(named, "P")

    map_at = text.index("## Steps for each BPMN change")
    assert text.index("## Notes for the implementer") < map_at < text.index("## Steps by layer")
    assert (
        "| BPMN change | Database |\n|---|---|\n| Check \\| budget · `INSERT_TASK` | S1 |" in text
    )


def test_a_plan_without_steps_has_no_change_map() -> None:
    empty = plan().model_copy(update={"steps": (), "checklist_coverage": ()})

    assert "## Steps for each BPMN change" not in render(empty, "P")


def test_the_indonesian_markdown_says_layer() -> None:
    text = render(plan().model_copy(update={"language": "id"}), "P")

    assert "## Peta perubahan ke langkah" in text
    assert "| Perubahan BPMN | Database |" in text
    assert "## Langkah per lapisan" in text
