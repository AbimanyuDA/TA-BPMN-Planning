from itertools import pairwise

from app.bpmn.parser import parse_bpmn
from app.plans.notices import Registered, call_notices
from tests.bpmn_builder import bpmn


def _l0(*calls: tuple[str, str, str | None]) -> object:
    nodes: list[tuple[str, str, str] | tuple[str, str, str, dict[str, str]]] = [
        ("S", "startEvent", "Start")
    ]
    for key, name, target in calls:
        nodes.append((key, "callActivity", name, {"calledElement": target} if target else {}))
    nodes.append(("E", "endEvent", "End"))
    keys = ["S", *(c[0] for c in calls), "E"]
    return parse_bpmn(bpmn(nodes, list(pairwise(keys)), process_id="APP-L0")).process("APP-L0")


LEAVE = Registered(process_id="p-leave", name="Pengajuan cuti", level=1)


def test_a_new_call_to_a_process_nobody_added_is_an_early_design() -> None:
    old, new = _l0(), _l0(("C1", "Pengajuan lembur", "LEMBUR-L1-PENGAJUAN"))

    (notice,) = call_notices(old, new, {}, "id")

    assert notice.kind == "early_design" and notice.element == "C1"
    assert "Rancangan awal" in notice.message and "LEMBUR-L1-PENGAJUAN" in notice.message


def test_a_new_call_to_a_registered_process_is_planned_there() -> None:
    old, new = _l0(), _l0(("C1", "Pengajuan cuti", "CUTI-L1-PENGAJUAN"))

    (notice,) = call_notices(old, new, {"CUTI-L1-PENGAJUAN": LEAVE}, "en")

    assert notice.kind == "detailed_elsewhere" and notice.process_id == "p-leave"
    assert '"Pengajuan cuti" (L1)' in notice.message


def test_a_call_without_a_target_says_what_is_missing() -> None:
    old, new = _l0(), _l0(("C1", "Something new", None))

    (notice,) = call_notices(old, new, {}, "en")

    assert notice.kind == "early_design" and "calledElement" in notice.message


def test_a_removed_call_leaves_the_called_process_alone() -> None:
    old, new = _l0(("C1", "Pengajuan cuti", "CUTI-L1-PENGAJUAN")), _l0()

    (notice,) = call_notices(old, new, {"CUTI-L1-PENGAJUAN": LEAVE}, "id")

    assert notice.kind == "no_longer_called" and notice.process_id == "p-leave"


def test_an_unchanged_diagram_gives_no_notice() -> None:
    same = _l0(("C1", "Pengajuan cuti", "CUTI-L1-PENGAJUAN"))
    assert call_notices(same, same, {"CUTI-L1-PENGAJUAN": LEAVE}, "en") == []


def test_the_map_names_calls_to_nothing_and_processes_nothing_calls() -> None:
    from datetime import UTC, datetime

    from app.plans.notices import map_notices
    from app.processes.models import Process, ProcessVersion
    from app.processes.process_map import CallLink, ProcessMap

    now = datetime.now(UTC)
    version = ProcessVersion(id="v", kind="baseline", xml_hash="h", created_at=now, updated_at=now)

    def process(pid: str, name: str, level: int) -> Process:
        return Process(
            id=pid,
            project_id="pr",
            bpmn_process_id=pid.upper(),
            name=name,
            source_path=None,
            created_at=now,
            baseline=version,
            level=level,
        )

    landscape = process("l0", "Peta", 0)
    leave, orphan = process("l1", "Pengajuan cuti", 1), process("l3", "Lihat sisa cuti", 3)
    links = [
        CallLink(
            from_process="l0",
            element_id="A",
            element_name="Pengajuan cuti",
            called_element="L1",
            to_process="l1",
        ),
        CallLink(
            from_process="l0",
            element_id="B",
            element_name="Pengajuan lembur",
            called_element="LEMBUR-L1",
            to_process=None,
        ),
    ]

    notices = map_notices(ProcessMap(processes=[landscape, leave, orphan], links=links), "en")

    assert [(n.kind, n.element or n.process_id) for n in notices] == [
        ("early_design", "B"),
        ("not_called", "l3"),
    ]
    assert "LEMBUR-L1" in notices[0].message


def test_a_new_manual_task_says_it_happens_outside_the_app() -> None:
    old = _l0()
    new = parse_bpmn(
        bpmn(
            [
                ("S", "startEvent", "S"),
                ("M", "manualTask", "Umumkan jatah"),
                ("E", "endEvent", "E"),
            ],
            [("S", "M"), ("M", "E")],
            process_id="APP-L0",
        )
    ).process("APP-L0")

    (notice,) = call_notices(old, new, {}, "id")

    assert notice.kind == "outside_app" and notice.element == "M"
    assert "di luar aplikasi" in notice.message and "konfirmasi ke user" in notice.message
