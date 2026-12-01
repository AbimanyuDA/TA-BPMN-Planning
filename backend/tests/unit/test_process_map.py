from datetime import UTC, datetime
from itertools import pairwise

from app.bpmn.parser import parse_bpmn
from app.processes.models import Process, ProcessVersion
from app.processes.process_map import build_map
from tests.bpmn_builder import bpmn

NOW = datetime(2026, 11, 10, tzinfo=UTC)


def process(pid: str, bpmn_id: str, level: int | None, created: int = 0) -> Process:
    version = ProcessVersion(
        id=f"v{pid}", kind="baseline", xml_hash="h", created_at=NOW, updated_at=NOW
    )
    return Process(
        id=pid,
        project_id="p",
        bpmn_process_id=bpmn_id,
        name=bpmn_id,
        source_path=None,
        created_at=NOW.replace(minute=created),
        baseline=version,
        level=level,
    )


def model(bpmn_id: str, *calls: tuple[str, str, str]) -> object:
    nodes = [
        ("S", "startEvent", "Mulai"),
        *[(i, "callActivity", n, {"calledElement": c}) for i, n, c in calls],
        ("E", "endEvent", "Selesai"),
    ]
    ids = ["S", *[c[0] for c in calls], "E"]
    raw = bpmn(nodes, list(pairwise(ids)), process_id=bpmn_id)
    return parse_bpmn(raw).processes[0]


def test_call_activities_link_a_process_to_the_ones_it_calls() -> None:
    l0, l1, l3 = process("a", "APP-L0", 0), process("b", "CUTI-L1", 1), process("c", "CUTI-L3", 3)

    result = build_map(
        [
            (
                l0,
                model("APP-L0", ("C1", "Pengajuan cuti", "CUTI-L1"), ("C2", "Lembur", "LEMBUR-L1")),
            ),
            (l1, model("CUTI-L1", ("C3", "Ajukan", "CUTI-L3"))),
            (l3, model("CUTI-L3")),
        ]
    )

    assert [(link.from_process, link.element_name, link.to_process) for link in result.links] == [
        ("a", "Pengajuan cuti", "b"),
        ("a", "Lembur", None),  # called, but no registered process defines LEMBUR-L1 yet
        ("b", "Ajukan", "c"),
    ]
    assert result.links[1].called_element == "LEMBUR-L1"
    assert [p.id for p in result.processes] == ["a", "b", "c"]


def test_when_two_processes_share_an_id_the_one_on_a_level_wins() -> None:
    old, new = process("old", "CUTI-L1", None, created=1), process("new", "CUTI-L1", 1, created=0)

    result = build_map(
        [
            (process("a", "APP", 0), model("APP", ("C1", "Cuti", "CUTI-L1"))),
            (old, model("CUTI-L1")),
            (new, model("CUTI-L1")),
        ]
    )

    assert result.links[0].to_process == "new"


def test_a_process_whose_file_no_longer_parses_is_kept_without_links() -> None:
    result = build_map([(process("a", "APP", 0), None)])

    assert [p.id for p in result.processes] == ["a"] and result.links == []
