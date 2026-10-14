from app.plans.contracts import allowed_values, unknown_values
from app.plans.models import CodeSketch, Evidence, Step, StepTarget

DDL = Evidence(
    id="E4",
    path="backend/migrations/000005_operations.up.sql",
    start_line=1,
    end_line=6,
    quote=(
        "CREATE TABLE purchase_requests (\n"
        " id uuid PRIMARY KEY,\n"
        " status text NOT NULL CHECK(status IN('DRAFT','SUBMITTED','APPROVED')),\n"
        " reason text\n);"
    ),
    kind="graph",
)


def step(step_id: str, path: str, sketch: str, layer: str = "db") -> Step:
    return Step(
        id=step_id,
        change_ids=("INSERT_TASK:X",),
        layer=layer,  # type: ignore[arg-type]
        action="MODIFY",
        target=StepTarget(path=path),
        title="t",
        description="d",
        rationale="r",
        evidence=(),
        code_sketch=CodeSketch(language="go", content=sketch),
        depends_on=(),
        acceptance_criteria=(),
        confidence=0.8,
        trust="inferred",
    )


def test_constraints_are_read_with_table_column_and_line() -> None:
    (allowed,) = allowed_values([DDL])

    assert (allowed.table, allowed.column) == ("purchase_requests", "status")
    assert allowed.values == {"DRAFT", "SUBMITTED", "APPROVED"}
    assert allowed.where == "backend/migrations/000005_operations.up.sql:3"


def test_a_new_status_without_a_migration_is_a_high_finding() -> None:
    store = step("S1", "backend/store.go", 'd.Status = "BUDGET_CHECKED"\nd.Status = "SUBMITTED"')

    (finding,) = unknown_values([store], allowed_values([DDL]))

    assert finding.severity == "high" and finding.step_ids == ("S1",)
    assert "'BUDGET_CHECKED'" in finding.message and "purchase_requests.status" in finding.message


def test_a_migration_step_that_adds_the_value_settles_it() -> None:
    store = step("S1", "backend/store.go", 'd.Status = "BUDGET_CHECKED"')
    migration = step(
        "S2",
        "backend/migrations/000010_budget_check.up.sql",
        "ALTER TABLE purchase_requests DROP CONSTRAINT purchase_requests_status_check;\n"
        "ALTER TABLE purchase_requests ADD CONSTRAINT purchase_requests_status_check "
        "CHECK (status IN ('DRAFT','SUBMITTED','BUDGET_CHECKED','APPROVED'));",
    )

    assert unknown_values([store, migration], allowed_values([DDL])) == []


def test_other_columns_and_lowercase_strings_are_ignored() -> None:
    sketch = 'action := "check-budget"\nreason = "Over budget"\nkind: "INVOICE"'
    assert unknown_values([step("S1", "backend/store.go", sketch)], allowed_values([DDL])) == []


def test_postgres_any_array_and_enum_types_are_understood() -> None:
    dumped = Evidence(
        id="E1",
        path="db/schema.sql",
        start_line=1,
        end_line=4,
        quote=(
            "CREATE TYPE order_state AS ENUM ('NEW', 'PAID');\n"
            "CREATE TABLE orders (state order_state NOT NULL,\n"
            " status text CHECK ((status = ANY (ARRAY['OPEN'::text, 'CLOSED'::text]))));"
        ),
        kind="graph",
    )

    allowed = {(a.table, a.column): a.values for a in allowed_values([dumped])}

    assert allowed[("orders", "status")] == {"OPEN", "CLOSED"}
    assert allowed[("orders", "state")] == {"NEW", "PAID"}


def test_a_later_migration_replaces_the_allowed_values() -> None:
    widened = Evidence(
        id="E9",
        path="backend/migrations/000010_budget.up.sql",
        start_line=1,
        end_line=2,
        quote=(
            "ALTER TABLE purchase_requests ADD CONSTRAINT purchase_requests_status_check "
            "CHECK (status IN ('DRAFT','SUBMITTED','BUDGET_CHECKED','APPROVED'));"
        ),
        kind="graph",
    )
    store = step("S1", "backend/store.go", 'd.Status = "BUDGET_CHECKED"')

    assert unknown_values([store], allowed_values([widened, DDL])) == []


def test_down_migrations_and_screens_do_not_count() -> None:
    store = step("S1", "backend/store.go", 'd.Status = "BUDGET_CHECKED"')
    down = step(
        "S2",
        "backend/migrations/000010_budget.down.sql",
        "CHECK (status IN ('DRAFT','SUBMITTED','BUDGET_CHECKED'))",
    )
    screen = step("S3", "frontend/panel.tsx", 'filter.status = "ARCHIVED"', layer="ui")

    findings = unknown_values([store, down, screen], allowed_values([DDL]))

    assert [f.step_ids for f in findings] == [("S1",)]
