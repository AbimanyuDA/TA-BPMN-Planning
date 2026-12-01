import pytest

from app.processes.levels import detect_level


@pytest.mark.parametrize(
    ("path", "process_id", "level"),
    [
        ("docs/bpm-haqi/level-0/l0-simple-erp.bpmn", "X", 0),
        ("docs/bpm-haqi/level-3-p2p/approve-pr.bpmn", "X", 3),
        ("docs/proses-cuti/level_2/pengajuan.bpmn", "X", 2),
        ("docs/bpmn/l1-core-processes.bpmn", "X", 1),
        ("docs/bpmn/L2_procure.bpmn", "X", 2),
        ("docs/proses-cuti/pengajuan-cuti.bpmn", "LV-L2-001", 2),
        ("docs/bpmn/p2p.bpmn", "P2P-L3-SUBMIT", 3),
        ("docs/bpmn/flow.bpmn", "Process_1", None),
        (None, "Process_1", None),
        ("docs/bpmn/level-7/x.bpmn", "X", None),
        ("docs/bpmn/travel-l2-x.bpmn", "X", None),  # "l2" in the middle of a name is not a level
    ],
)
def test_the_level_comes_from_the_folder_the_file_name_or_the_process_id(
    path: str | None, process_id: str, level: int | None
) -> None:
    assert detect_level(path, process_id) == level


def test_the_folder_wins_over_the_process_id() -> None:
    assert detect_level("level-1/x.bpmn", "LV-L3-001") == 1
