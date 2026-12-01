from app.plans.coordination import conflict_notices, elsewhere_lines
from app.plans.models import Plan


def _plan(*steps: tuple[str, str, str]) -> Plan:
    """A stored plan with these (action, path, title) steps and nothing else that matters here."""
    from tests.unit.test_plan_markdown import plan as sample  # a complete Plan to copy

    base = sample()
    first = base.steps[0]
    return base.model_copy(
        update={
            "steps": tuple(
                first.model_copy(
                    update={
                        "id": f"S{i}",
                        "action": action,
                        "title": title,
                        "target": first.target.model_copy(update={"path": path}),
                    }
                )
                for i, (action, path, title) in enumerate(steps, start=1)
            )
        }
    )


ROLE = _plan(
    ("CREATE", "backend/migrations/000003_add_hrd_role.up.sql", "Add the HRD role"),
    ("MODIFY", "backend/internal/leave/domain/leave_request.go", "HRD may set allowances"),
)
BALANCE = _plan(("CREATE", "backend/migrations/000003_balance_check.up.sql", "Balance check"))


def test_later_processes_hear_what_earlier_ones_create_and_change() -> None:
    lines = elsewhere_lines("Tetapkan jatah tahunan", ROLE)

    assert lines == [
        "Tetapkan jatah tahunan: new backend/migrations/000003_add_hrd_role.up.sql "
        "(Add the HRD role)",
        "Tetapkan jatah tahunan: changes backend/internal/leave/domain/leave_request.go "
        "(HRD may set allowances)",
    ]


def test_two_plans_taking_the_same_migration_number_are_a_conflict() -> None:
    (notice,) = conflict_notices([("Tetapkan jatah", ROLE), ("Permintaan cuti", BALANCE)], "en")

    assert notice.kind == "conflict"
    assert "000003" in notice.message
    assert "Tetapkan jatah" in notice.message and "Permintaan cuti" in notice.message


def test_the_same_file_created_twice_is_a_conflict() -> None:
    (notice,) = conflict_notices([("Kelola jatah", ROLE), ("Tetapkan jatah", ROLE)], "en")

    assert "000003_add_hrd_role.up.sql" in notice.message


def test_plans_that_do_not_overlap_give_nothing() -> None:
    assert conflict_notices([("Tetapkan jatah", ROLE)], "en") == []
