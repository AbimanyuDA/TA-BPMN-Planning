from app.agents.planner.answers import AnalystAnswer, DraftStep, NotNeeded
from app.diff.changes import Change, ChecklistItem
from app.plans.assemble import assemble
from app.plans.evidence import EvidenceBook, Inventory
from app.plans.models import Evidence

INSERT = Change(
    id="INSERT_TASK:X",
    type="INSERT_TASK",
    category="composite",
    summary='"Check budget" was inserted between "Submit" and "Review"',
    new_key="X",
    checklist=(
        ChecklistItem("db.schema", "db", "Columns for the step's data"),
        ChecklistItem("api.endpoint", "api", "Endpoint that records the step"),
        ChecklistItem("ui.screen", "ui", "Screen for the step"),
        ChecklistItem("style.screen", "style", "Styles for that screen"),
    ),
)
INVENTORY = Inventory(
    files={
        "backend/internal/purchasing/adapter/http/handler.go": "api",
        "backend/migrations/000005_operations.up.sql": "db",
        "frontend/features/purchasing/purchase-request-panel.tsx": "ui",
    },
    symbols=frozenset({"backend/internal/purchasing/adapter/http/handler.go::prAction"}),
)
ALIASES = {"C1": INSERT.id}


def book() -> EvidenceBook:
    b = EvidenceBook()
    b.add(
        Evidence(
            id="",
            path="backend/internal/purchasing/adapter/http/handler.go",
            start_line=37,
            end_line=47,
            quote="func (h Handler) prAction(...)",
            kind="baseline",
            layer="api",
        )
    )
    b.add(
        Evidence(
            id="",
            path="frontend/features/purchasing/purchase-request-panel.tsx",
            start_line=4,
            end_line=28,
            quote="export function PurchaseRequestPanel()",
            kind="exemplar",
            layer="ui",
        )
    )
    return b


def draft(**overrides: object) -> DraftStep:
    values: dict[str, object] = {
        "change_ids": ["C1"],
        "layer": "api",
        "action": "MODIFY",
        "path": "backend/internal/purchasing/adapter/http/handler.go",
        "symbol": "prAction",
        "title": "Accept the check-budget action",
        "description": "Add a case.",
        "rationale": "The new step is recorded through the same action route.",
        "evidence": ["E1"],
        "code_language": "go",
        "code_sketch": 'case "check-budget":',
        "acceptance_criteria": ["POST /purchase-requests/{id}/check-budget returns 200"],
        "checklist_items": ["api.endpoint"],
        "confidence": 0.8,
    }
    values.update(overrides)
    return DraftStep.model_validate(values)


def run(drafts: list[DraftStep], analysis: AnalystAnswer | None = None):  # type: ignore[no-untyped-def]
    analyses = {INSERT.id: analysis or AnalystAnswer()}
    return assemble([INSERT], ALIASES, analyses, drafts, INVENTORY, book())


def test_valid_steps_are_ordered_by_layer_and_depend_on_the_layer_before() -> None:
    result = run(
        [
            draft(),
            draft(
                layer="ui",
                path="frontend/features/purchasing/purchase-request-panel.tsx",
                symbol=None,
                title="Add a check-budget button",
                evidence=["E2"],
                checklist_items=["ui.screen"],
            ),
            draft(
                layer="db",
                action="CREATE",
                path="backend/migrations/000006_budget_check.up.sql",
                symbol=None,
                title="Add the budget check columns",
                evidence=[],
                checklist_items=["db.schema"],
            ),
        ]
    )

    assert [(s.id, s.layer) for s in result.steps] == [("S1", "db"), ("S2", "api"), ("S3", "ui")]
    assert [s.depends_on for s in result.steps] == [(), ("S1",), ("S2",)]
    assert [s.trust for s in result.steps] == ["inferred", "confirmed_baseline", "inferred"]
    assert result.steps[1].change_ids == (INSERT.id,)
    assert result.dropped == []


def test_made_up_files_symbols_and_evidence_are_dropped_and_counted() -> None:
    result = run(
        [
            draft(path="backend/internal/purchasing/adapter/http/budget.go", title="Edit a ghost"),
            draft(symbol="checkBudgetHandler", title="Edit a ghost symbol"),
            draft(evidence=["E1", "E99"], title="Cite a ghost excerpt"),
            draft(action="CREATE", path="somewhere/else/new.go", title="Create far away"),
            draft(path="../../etc/passwd", title="Escape"),
            draft(change_ids=["C9"], title="For no change"),
        ]
    )

    reasons = sorted((d.what, d.reason) for d in result.dropped)
    assert reasons == [
        ("evidence", "id was never given"),
        ("step", "MODIFY of a file the index does not have"),
        ("step", "names no known change"),
        ("step", "new file outside the project's folders"),
        ("step", "path outside the project"),
        ("symbol", "symbol not found in that file"),
    ]
    kept = {s.title: s for s in result.steps}
    assert kept["Edit a ghost symbol"].target.symbol is None
    assert [e.id for e in kept["Cite a ghost excerpt"].evidence] == ["E1"]


def test_creating_a_file_that_exists_becomes_a_modification() -> None:
    result = run([draft(action="CREATE", symbol=None)])

    assert result.steps[0].action == "MODIFY"
    assert "already exists" in result.notes[0]


def test_new_files_may_open_one_new_subfolder_of_a_known_folder() -> None:
    result = run(
        [
            draft(
                layer="ui",
                action="CREATE",
                path="frontend/features/purchasing/budget/budget-check.tsx",
                symbol=None,
                checklist_items=["ui.screen"],
            )
        ]
    )

    assert result.steps and result.steps[0].action == "CREATE"


def test_coverage_marks_addressed_not_applicable_and_missing() -> None:
    analysis = AnalystAnswer(
        not_applicable=[NotNeeded(checklist_item="style.screen", reason="The panel's styles fit.")]
    )

    result = run([draft()], analysis)

    status = {c.item_id: (c.status, c.step_ids, c.reason) for c in result.coverage}
    assert status["api.endpoint"] == ("addressed", ("S1",), None)
    assert status["style.screen"] == ("not_applicable", (), "The panel's styles fit.")
    assert status["db.schema"][0] == "missing" and status["ui.screen"][0] == "missing"


def test_a_change_without_steps_or_reasons_is_noted() -> None:
    result = run([])

    assert result.notes == [f"No step and no reason given for change {INSERT.id}."]
