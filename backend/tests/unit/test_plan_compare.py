from app.plans.compare import compare
from app.plans.models import CodeSketch, StepTarget
from tests.plan_builders import make_plan, make_step


def test_steps_are_matched_by_what_they_do_not_by_their_id() -> None:
    before = make_plan(
        (
            make_step("S1", "db", "migrations/000010_a.up.sql"),
            make_step("S2", "api", "internal/handler.go"),
        )
    )
    # A new db step shifts every id; the api step is the same step under a new id.
    after = make_plan(
        (
            make_step("S1", "db", "migrations/000010_a.up.sql"),
            make_step("S2", "db", "migrations/000011_b.up.sql"),
            make_step("S3", "api", "internal/handler.go"),
        ),
        id="plan-2",
        version=2,
    )

    result = compare(before, after)

    assert [s.id for s in result.added] == ["S2"]
    assert result.removed == ()
    assert result.changed == ()
    assert result.unchanged == 2


def test_a_step_that_was_rewritten_lists_the_fields_that_differ() -> None:
    before = make_plan((make_step("S1", "api", "internal/handler.go"),))
    after = make_plan(
        (
            make_step(
                "S1",
                "api",
                "internal/handler.go",
                description="Return 409 when the budget is exceeded.",
                code_sketch=CodeSketch(language="go", content="func B() {}\n"),
            ),
        ),
        id="plan-2",
        version=2,
    )

    [changed] = compare(before, after).changed

    assert changed.before.id == "S1" and changed.after.id == "S1"
    assert changed.fields == ("description", "code_sketch")


def test_removed_steps_and_a_changed_symbol_are_separate_steps() -> None:
    before = make_plan(
        (
            make_step(
                "S1",
                "usecase",
                "internal/pr.go",
                target=StepTarget(path="internal/pr.go", symbol="Approve"),
            ),
            make_step("S2", "ui", "web/src/pages/PR.tsx"),
        )
    )
    after = make_plan(
        (
            make_step(
                "S1",
                "usecase",
                "internal/pr.go",
                target=StepTarget(path="internal/pr.go", symbol="CheckBudget"),
            ),
        ),
        id="plan-2",
        version=2,
    )

    result = compare(before, after)

    assert [s.target.symbol for s in result.added] == ["CheckBudget"]
    assert [s.id for s in result.removed] == ["S1", "S2"]
    assert result.unchanged == 0


def test_constraints_added_since_the_older_version_are_listed() -> None:
    before = make_plan(constraints=("Pakai soft delete.",))
    after = make_plan(
        constraints=("Pakai soft delete.", "Jangan ubah tabel users."), id="plan-2", version=2
    )

    result = compare(before, after)

    assert result.constraints_added == ("Jangan ubah tabel users.",)
    assert (result.from_version, result.to_version) == (1, 2)
