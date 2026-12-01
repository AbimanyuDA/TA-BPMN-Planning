from app.bpmn.parser import parse_bpmn
from app.diff.changes import Change
from app.diff.differ import DiffResult, diff_processes
from app.diff.matcher import MatchSettings
from tests.bpmn_builder import bpmn

SUBMIT = ("A", "userTask", "Ajukan permintaan cuti")
REVIEW = ("B", "userTask", "Tinjau permintaan cuti")
CHECK = ("C", "serviceTask", "Periksa sisa cuti")
AUTO_REJECT = ("R", "serviceTask", "Tolak pengajuan otomatis")
START, END = ("S", "startEvent", "Mulai"), ("E", "endEvent", "Selesai")
DECISION = ("G", "exclusiveGateway", "Sisa cuti cukup?", {"default": "F_G_R"})
MERGE = ("M", "exclusiveGateway", "")
BRANCH_NAMES = {("G", "B"): "Cukup", ("G", "R"): "Tidak cukup"}

BASE = bpmn([START, SUBMIT, REVIEW, END], [("S", "A"), ("A", "B"), ("B", "E")])
# The check is new and so is the decision behind it: no relation between old steps changes there.
CHECKED = bpmn(
    [START, SUBMIT, CHECK, DECISION, REVIEW, AUTO_REJECT, MERGE, END],
    [
        ("S", "A"),
        ("A", "C"),
        ("C", "G"),
        ("G", "B", "days &lt;= remainingDays"),
        ("G", "R"),
        ("B", "M"),
        ("R", "M"),
        ("M", "E"),
    ],
    flow_names=BRANCH_NAMES,
)
# The decision sits between two steps that both existed before.
DECIDED = bpmn(
    [START, SUBMIT, DECISION, REVIEW, AUTO_REJECT, MERGE, END],
    [
        ("S", "A"),
        ("A", "G"),
        ("G", "B", "days &lt;= remainingDays"),
        ("G", "R"),
        ("B", "M"),
        ("R", "M"),
        ("M", "E"),
    ],
    flow_names=BRANCH_NAMES,
)


def diff(old: bytes, new: bytes) -> DiffResult:
    return diff_processes(
        parse_bpmn(old).processes[0], parse_bpmn(new).processes[0], None, MatchSettings()
    )


def one(result: DiffResult, change_type: str) -> Change:
    (change,) = [c for c in result.changes if c.type == change_type]
    return change


def test_a_new_decision_behind_a_new_step_is_reported_with_its_branches() -> None:
    decision = one(diff(BASE, CHECKED), "ADD_DECISION")

    assert decision.id == "ADD_DECISION:G"
    assert decision.category == "composite" and decision.covered_by is None
    assert decision.new_key == "C"
    assert decision.details["gateway"] == "G"
    assert decision.details["name"] == "Sisa cuti cukup?"
    assert decision.details["after_name"] == "Periksa sisa cuti"
    assert decision.details["branches"] == [
        {
            "to": "B",
            "label": "Cukup",
            "condition": "days <= remainingDays",
            "default": False,
            "to_name": "Tinjau permintaan cuti",
        },
        {
            "to": "R",
            "label": "Tidak cukup",
            "condition": None,
            "default": True,
            "to_name": "Tolak pengajuan otomatis",
        },
    ]
    assert decision.summary == (
        'New decision "Sisa cuti cukup?" after "Periksa sisa cuti": '
        '"Cukup" when days <= remainingDays goes to "Tinjau permintaan cuti"; '
        'otherwise "Tidak cukup" goes to "Tolak pengajuan otomatis".'
    )
    assert [i.id for i in decision.checklist] == [
        "state.guard",
        "usecase.branch",
        "ui.outcome",
        "api.decision",
        "test.branches",
    ]


def test_an_unnamed_decision_is_not_called_a_decision_twice() -> None:
    unnamed = CHECKED.replace(b'name="Sisa cuti cukup?"', b'name=""')

    added = one(diff(BASE, unnamed), "ADD_DECISION")
    removed = one(diff(unnamed, BASE), "REMOVE_DECISION")

    assert added.summary.startswith('New decision after "Periksa sisa cuti": ')
    assert removed.summary.startswith('Removed the decision after "Periksa sisa cuti"')


def test_a_step_that_starts_a_new_branch_says_which_branch() -> None:
    added = next(c for c in diff(BASE, CHECKED).changes if c.id == "ACTIVITY_ADDED:R")

    assert added.details["branch"] == {
        "gateway": "G",
        "name": "Sisa cuti cukup?",
        "label": "Tidak cukup",
    }
    assert 'on the "Tidak cukup" branch of "Sisa cuti cukup?"' in added.summary


def test_a_decision_between_existing_steps_stays_a_branch_carrying_the_whole_decision() -> None:
    result = diff(BASE, DECIDED)
    (branch,) = [c for c in result.changes if c.type == "ADD_BRANCH"]

    assert not [c for c in result.changes if c.type == "ADD_DECISION"]
    assert branch.details["decision"]["name"] == "Sisa cuti cukup?"
    assert [b["to"] for b in branch.details["decision"]["branches"]] == ["B", "R"]


def test_a_redrawn_decision_with_a_new_id_is_not_new() -> None:
    redrawn = (
        CHECKED.replace(b'"G"', b'"G2"')
        .replace(b"F_G_", b"F_G2_")
        .replace(b'"F_G2_R"', b'"F_G2_R"')
    )

    assert not [c for c in diff(CHECKED, redrawn).changes if c.type.endswith("_DECISION")]


def test_a_decision_that_is_gone_is_a_removed_decision() -> None:
    result = diff(CHECKED, BASE)
    decision = one(result, "REMOVE_DECISION")
    removed = next(c for c in result.changes if c.id == "ACTIVITY_REMOVED:R")

    assert decision.old_key == "C" and decision.details["name"] == "Sisa cuti cukup?"
    assert decision.summary.startswith(
        'Removed the decision "Sisa cuti cukup?" after "Periksa sisa cuti"'
    )
    assert 'from the "Tidak cukup" branch of "Sisa cuti cukup?"' in removed.summary
    assert [i.id for i in decision.checklist] == [
        "state.guard",
        "usecase.branch",
        "ui.decision",
        "db.migration",
        "test.branches",
    ]


def test_an_unchanged_decision_is_not_reported() -> None:
    renamed = CHECKED.replace(b'name="Ajukan permintaan cuti"', b'name="Kirim permintaan cuti"')

    types = [c.type for c in diff(CHECKED, renamed).changes]

    assert types == ["ACTIVITY_RENAMED"]


def test_a_plan_keeps_what_it_needs_to_draw_the_decision() -> None:
    from app.plans.models import ChangeRef

    result = diff(BASE, CHECKED)
    decision = ChangeRef.of(one(result, "ADD_DECISION"))
    added = ChangeRef.of(next(c for c in result.changes if c.id == "ACTIVITY_ADDED:R"))

    assert decision.details["name"] == "Sisa cuti cukup?"
    assert len(decision.details["branches"]) == 2  # type: ignore[arg-type]
    assert added.details == {}


def test_a_note_on_a_new_decision_travels_with_it() -> None:
    noted = CHECKED.replace(
        b"</bpmn:process>",
        b'<bpmn:textAnnotation id="N1"><bpmn:text>Cuti bersama tidak dihitung.</bpmn:text>'
        b'</bpmn:textAnnotation><bpmn:association id="A1" sourceRef="G" targetRef="N1" />'
        b"</bpmn:process>",
    )

    decision = one(diff(BASE, noted), "ADD_DECISION")

    assert decision.details["notes"] == ["Cuti bersama tidak dihitung."]
