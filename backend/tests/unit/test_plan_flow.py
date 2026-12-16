"""The new version of the process as the agents read it (docs/plans/m25-konteks-alur.md)."""

from app.bpmn.parser import parse_bpmn
from app.plans.flow import flow_lines
from tests.bpmn_builder import document, process_xml

RULE = "Mendesak bila barang habis dalam 2 hari."


def order(inner: str = "parallelGateway") -> bytes:
    note = (
        f'<bpmn:textAnnotation id="N1"><bpmn:text>{RULE}</bpmn:text></bpmn:textAnnotation>'
        '<bpmn:association id="A1" sourceRef="x1" targetRef="N1" />'
    )
    return document(
        process_xml(
            [
                ("S", "startEvent", "Mulai"),
                ("ASK", "userTask", "Minta barang"),
                ("x1", "exclusiveGateway", "Mendesak?"),
                ("g1", inner, ""),
                ("WHY", "userTask", "Tulis alasan"),
                ("ALT", "userTask", "Pilih pemasok lain"),
                ("g2", inner, ""),
                ("x2", "exclusiveGateway", ""),
                ("OK", "userTask", "Setujui"),
                ("E", "endEvent", "Selesai"),
            ],
            [
                ("S", "ASK"),
                ("ASK", "x1"),
                ("x1", "g1"),
                ("x1", "x2"),
                ("g1", "WHY"),
                ("g1", "ALT"),
                ("WHY", "g2"),
                ("ALT", "g2"),
                ("g2", "x2"),
                ("x2", "OK"),
                ("OK", "E"),
            ],
            lanes={"Staf": ["S", "ASK", "x1", "g1", "WHY", "ALT", "g2", "x2"], "Kepala": ["OK"]},
            flow_names={("x1", "g1"): "Ya", ("x1", "x2"): "Tidak"},
            extra=note,
        )
    )


def lines(handling: str = "full", inner: str = "parallelGateway") -> list[str]:
    process = parse_bpmn(order(inner)).processes[0]
    return list(flow_lines(process, {"WHY", "ALT"}, handling))  # type: ignore[arg-type]


def test_steps_come_in_flow_order_with_who_does_them_and_what_is_new() -> None:
    text = "\n".join(lines())

    assert text.index('"Minta barang"') < text.index('"Tulis alasan" (Staf, user task, NEW)')
    assert text.index('"Tulis alasan" (Staf') < text.index('"Setujui" (Kepala, user task)')


def test_a_gateway_brings_its_name_its_note_and_its_branches() -> None:
    text = "\n".join(lines())

    assert 'exclusive choice "Mendesak?": exactly one of' in text
    assert f'note: "{RULE}"' in text
    assert '"Ya" ->' in text and '"Tidak" ->' in text


def test_a_merge_says_what_it_waits_for() -> None:
    assert 'after all of "Tulis alasan", "Pilih pemasok lain" are done' in "\n".join(lines())
    assert "after every chosen one of" in "\n".join(lines(inner="inclusiveGateway"))


def test_only_the_full_method_says_what_a_stack_means() -> None:
    full, generic = "\n".join(lines()), "\n".join(lines("generic"))

    assert "XOR-AND" in full and "every branch has to finish" in full
    assert "XOR-AND" not in generic and "every branch has to finish" not in generic
    assert "no code of its own" in generic
    assert f'note: "{RULE}"' in generic


def test_a_loop_is_listed_once() -> None:
    xml = document(
        process_xml(
            [
                ("S", "startEvent", ""),
                ("j", "exclusiveGateway", ""),
                ("A", "userTask", "Isi"),
                ("x", "exclusiveGateway", "Lengkap?"),
                ("E", "endEvent", ""),
            ],
            [("S", "j"), ("j", "A"), ("A", "x"), ("x", "j"), ("x", "E")],
        )
    )
    found = flow_lines(parse_bpmn(xml).processes[0], set(), "full")

    assert sum(line.startswith('- "Isi"') for line in found) == 1
