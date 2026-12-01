"""Text annotations ("notes") carry the business rules people write next to a task or gateway."""

from app.bpmn.activity_graph import build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.diff.differ import DiffResult, diff_processes
from app.diff.matcher import MatchSettings
from tests.bpmn_builder import document, process_xml

NODES = [
    ("S", "startEvent", "Mulai"),
    ("A", "userTask", "Ajukan permintaan cuti"),
    ("C", "serviceTask", "Periksa sisa cuti"),
    ("E", "endEvent", "Selesai"),
]
FLOWS = [("S", "A"), ("A", "C"), ("C", "E")]
RULE = "Tolak otomatis kalau jumlah hari melebihi sisa cuti tahun ini."


def note(note_id: str, text: str, target: str | None = None, *, reverse: bool = False) -> str:
    xml = f'<bpmn:textAnnotation id="{note_id}"><bpmn:text>{text}</bpmn:text></bpmn:textAnnotation>'
    if target:
        source, dest = (note_id, target) if reverse else (target, note_id)
        xml += f'<bpmn:association id="as_{note_id}" sourceRef="{source}" targetRef="{dest}" />'
    return xml


def model(*notes: str) -> bytes:
    return document(process_xml(NODES, FLOWS, extra="".join(notes)))


def element(raw: bytes, element_id: str):  # type: ignore[no-untyped-def]
    process = parse_bpmn(raw).processes[0]
    return next(e for e in process.elements if e.id == element_id)


def diff(old: bytes, new: bytes) -> DiffResult:
    return diff_processes(
        parse_bpmn(old).processes[0], parse_bpmn(new).processes[0], None, MatchSettings()
    )


def test_a_note_joined_to_a_task_belongs_to_that_task() -> None:
    raw = model(note("N1", RULE, "C"))

    assert element(raw, "C").notes == (RULE,)
    graph = build_activity_graph(parse_bpmn(raw).processes[0])
    assert graph.activity("C").notes == (RULE,)
    assert parse_bpmn(raw).processes[0].notes == ()


def test_the_direction_of_the_line_does_not_matter() -> None:
    assert element(model(note("N1", RULE, "C", reverse=True)), "C").notes == (RULE,)


def test_notes_on_flows_and_loose_notes_belong_to_the_process() -> None:
    raw = model(note("N1", "Berlaku untuk semua karyawan tetap."), note("N2", "Wajib.", "F_A_C"))

    notes = parse_bpmn(raw).processes[0].notes
    assert notes == (
        "Berlaku untuk semua karyawan tetap.",
        'On the flow from "Ajukan permintaan cuti" to "Periksa sisa cuti": Wajib.',
    )


def test_a_note_outside_the_pool_still_reaches_its_task() -> None:
    raw = document(
        '<bpmn:collaboration id="COL"><bpmn:participant id="P" processRef="P1" />'
        + note("N1", RULE, "C")
        + "</bpmn:collaboration>",
        process_xml(NODES, FLOWS),
    )

    assert element(raw, "C").notes == (RULE,)


def test_writing_a_note_on_a_task_is_a_rule_change() -> None:
    result = diff(model(), model(note("N1", RULE, "C")))

    (change,) = result.changes
    assert change.type == "NOTE_CHANGED" and change.new_key == "C"
    assert change.details == {
        "element": "C",
        "on": '"Periksa sisa cuti"',
        "from": [],
        "to": [RULE],
    }
    assert change.summary == f'New note on "Periksa sisa cuti": "{RULE}"'
    assert change.checklist[0].id == "usecase.rule"


def test_editing_or_deleting_a_note_is_reported_too() -> None:
    edited = diff(model(note("N1", RULE, "C")), model(note("N1", "Tolak kalau sisa kurang.", "C")))
    deleted = diff(model(note("N1", RULE, "C")), model())

    assert edited.changes[0].summary.startswith('Changed the note on "Periksa sisa cuti"')
    assert deleted.changes[0].summary.startswith('Removed the note on "Periksa sisa cuti"')


def test_moving_a_note_on_the_canvas_changes_nothing() -> None:
    assert diff(model(note("N1", RULE, "C")), model(note("N9", RULE, "C"))).changes == ()


def test_a_new_task_brings_its_note_along() -> None:
    nodes = [*NODES[:3], ("R", "serviceTask", "Tolak pengajuan otomatis"), NODES[3]]
    old = document(process_xml(NODES, FLOWS))
    new = document(
        process_xml(
            nodes, [("S", "A"), ("A", "C"), ("C", "R"), ("R", "E")], extra=note("N1", RULE, "R")
        )
    )

    insert = next(c for c in diff(old, new).changes if c.type == "INSERT_TASK")
    assert insert.details["notes"] == [RULE]
    assert not [c for c in diff(old, new).changes if c.type == "NOTE_CHANGED"]


def test_a_note_on_the_process_itself_is_a_rule_change_of_the_process() -> None:
    (change,) = diff(model(), model(note("N1", "Cuti bersama tidak memotong jatah."))).changes

    assert change.id == "NOTE_CHANGED:process" and change.new_key is None
    assert change.summary == 'New note on the process: "Cuti bersama tidak memotong jatah."'
