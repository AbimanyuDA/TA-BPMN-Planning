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


def _two_changes(**update: object) -> Plan:
    """Four steps for one change and none for the other, with readable summaries."""
    steps = tuple(
        plan()
        .steps[0]
        .model_copy(
            update={"id": f"S{i}", "title": f"Step {i}", "depends_on": ("S1",) if i > 1 else ()}
        )
        for i in range(1, 5)
    )
    changes = (
        ChangeRef(
            id="INSERT_TASK:X",
            type="INSERT_TASK",
            summary='Inserted "Check budget" (Finance) between "Ask" and "Pay".',
            needs_human=False,
            new_key="X",
        ),
        ChangeRef(
            id="LANE_ADDED:Finance",
            type="LANE_ADDED",
            summary='New lane "Finance".',
            needs_human=True,
        ),
    )
    return plan().model_copy(update={"steps": steps, "changes": changes, **update})


def test_the_markdown_opens_with_what_a_reader_needs_first() -> None:
    text = render(plan(), "Procure-to-Pay")

    assert text.splitlines()[:3] == [
        "# Change plan: Procure-to-Pay",
        "",
        "Version 2 · complete · 1 step in 1 file · created 15 October 2026",
    ]
    order = [
        "## Summary",
        "## Read before writing code",
        "## BPMN changes",
        "## Build order",
        "## Steps by layer",
        "## Appendix",
    ]
    assert [text.index(h) for h in order] == sorted(text.index(h) for h in order)


def test_bpmn_changes_are_numbered_with_their_element_and_steps() -> None:
    text = render(_two_changes(), "P")

    assert "| # | Change | Element | Steps |\n|---|---|---|---|" in text
    assert '| B1 | Inserted "Check budget" (Finance) between "Ask" and "Pay" | X | S1–S4 |' in text
    assert '| B2 | New lane "Finance" (needs a human decision) | Finance | – |' in text
    assert "INSERT_TASK:X" not in text.split("## Appendix")[0]


def test_the_build_order_lists_every_step_once_with_what_it_waits_for() -> None:
    text = render(_two_changes(), "P")

    table = text.split("## Build order")[1].split("##")[0]
    assert "| Step | Layer | Action | File | After |" in table
    assert "| S1 | Database | create | `backend/migrations/000010_budget.up.sql` | – |" in table
    assert "| S4 | Database | create | `backend/migrations/000010_budget.up.sql` | S1 |" in table
    assert sum(line.startswith("| S") and line[3].isdigit() for line in table.splitlines()) == 4


def test_a_step_is_a_short_card_with_its_sketch_folded() -> None:
    text = render(plan(), "P")

    card = text.split("#### S1 · Allow the new status")[1].split("## Appendix")[0]
    assert "`backend/migrations/000010_budget.up.sql` · create · for B1" in card
    assert "Widen the constraint." in card
    assert "**Why:** The column has a CHECK constraint." in card
    assert "**Done when:**\n\n- The migration runs." in card
    assert (
        "<details><summary>Code sketch (sql, 1 line)</summary>\n\n"
        "```sql\nALTER TABLE t ADD CHECK (s IN ('A'));\n```\n\n</details>"
    ) in card
    assert "inferred" not in card and "90%" not in card


def test_only_a_doubtful_step_shows_how_sure_the_planner_is() -> None:
    card = render(plan(confidence=0.6), "P").split("#### S1")[1]

    assert "Check this: the planner is 60% sure (inferred)." in card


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
    assert "#### S1 · Evil ## Injected heading" in lines
    fence_open = next(line for line in lines if line.startswith("`````"))
    assert fence_open == "`````gox"
    assert "``a`b.go``" in text


def test_notes_come_first_and_a_repeated_question_is_asked_once() -> None:
    noted = plan().model_copy(
        update={
            "open_questions": (
                "Can HR set a quota for last year?",
                "Can HR set the quota for last year too?",
                "Who approves a quota change?",
            ),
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

    notes = text.split("## Read before writing code")[1].split("## BPMN changes")[0]
    assert "check with the user" in notes
    gateway = notes.index("**Unclear gateway**: Gateway G1")
    finding = notes.index("**Review finding**: The quota table is never read.")
    question = notes.index("**To confirm**: Can HR set a quota for last year?")
    other = notes.index("**To confirm**: Who approves a quota change?")
    elsewhere = notes.index("**Planned elsewhere**: Detailed in Lihat sisa cuti")
    assert gateway < finding < question < other < elsewhere
    assert "too?" not in text
    assert text.count("The quota table is never read.") == 1
    appendix = text.split("## Appendix")[1]
    assert "Other review findings (1)" in appendix
    assert "- **low**: Name the migration after the table." in appendix


def test_a_plan_without_notes_says_so() -> None:
    assert "Nothing to check." in render(plan(), "P")


def test_the_appendix_keeps_the_rest_folded_with_counts() -> None:
    text = render(plan().model_copy(update={"assumptions": ("A1", "A2"), "risks": ("R1",)}), "P")

    appendix = text.split("## Appendix")[1]
    assert (
        "<details><summary>Checklist coverage: 1 addressed, 0 not applicable, 0 missing"
        "</summary>" in appendix
    )
    assert "| B1 | `db.schema` | addressed | S1 |" in appendix
    assert "<details><summary>Assumptions (2)</summary>\n\n- A1\n- A2\n\n</details>" in appendix
    assert "<details><summary>Risks (1)</summary>" in appendix
    assert "- step: not a usable path (``a`b``)" in appendix
    assert "planner: m · prompt planner/3 · 2 calls · 15 tokens · 4 s" in appendix
    assert appendix.count("<details>") == appendix.count("</details>")


def test_a_plan_without_steps_has_no_build_order() -> None:
    empty = plan().model_copy(update={"steps": (), "checklist_coverage": ()})

    text = render(empty, "P")

    assert "## Build order" not in text
    assert "| B1 | Inserted it | X | – |" in text


def test_the_indonesian_markdown_reads_in_indonesian() -> None:
    text = render(_two_changes(language="id"), "P")

    assert "Versi 2 · lengkap · 4 langkah di 1 file · dibuat 15 Oktober 2026" in text
    for heading in (
        "## Perhatikan sebelum menulis kode",
        "## Perubahan BPMN",
        "## Urutan kerja",
        "## Langkah per lapisan",
        "## Lampiran",
    ):
        assert heading in text
    assert (
        '| B1 | "Check budget" (Finance) disisipkan di antara "Ask" dan "Pay" | X | S1–S4 |' in text
    )
    assert '| B2 | Lane baru "Finance" (perlu keputusan manusia) | Finance | – |' in text
    assert "`backend/migrations/000010_budget.up.sql` · buat · untuk B1" in text
    assert "**Selesai bila:**" in text
