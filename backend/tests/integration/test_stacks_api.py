"""The τ panel's endpoint, and a diff run once without τ handling for the comparison dialog."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from app.main import create_app
from tests.fakes import local_client
from tests.unit.test_matcher import FakeEmbedder

pytestmark = pytest.mark.integration

CASE = Path(__file__).parents[3] / "eval/ground_truth/simple-cuti/studi-kasus-stack"
BASELINE = CASE / "model/l2-permintaan-cuti-stack.bpmn"
DRAFT = CASE / "01-dokumen-wajib-semua/l2-permintaan-cuti.bpmn"  # an OR block becomes AND


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings=test_settings, embedder=FakeEmbedder())
    with local_client(app) as client:
        yield client


@pytest.fixture
def process_id(api: TestClient, tmp_path: Path) -> str:
    root = tmp_path / "cuti"
    (root / "docs").mkdir(parents=True)
    shutil.copy(BASELINE, root / "docs" / "l2-permintaan-cuti.bpmn")
    project = api.post("/api/v1/projects", json={"name": "Cuti", "root_path": str(root)})
    assert project.status_code == 201, project.text
    process = api.post(
        f"/api/v1/projects/{project.json()['id']}/processes",
        json={
            "source_path": "docs/l2-permintaan-cuti.bpmn",
            "bpmn_process_id": "CUTI-L2-PERMINTAAN",
        },
    )
    assert process.status_code == 201, process.text
    return str(process.json()["id"])


def test_the_stacks_of_the_given_xml_are_listed(api: TestClient, process_id: str) -> None:
    response = api.post(
        f"/api/v1/processes/{process_id}/stacks", json={"xml": BASELINE.read_text()}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["handling"] == "full"
    assert body["counts"] == {"XOR-AND": 1, "XOR-OR": 1, "AND-OR": 1}
    assert body["taus"] == 8
    assert all(stack["obligations"] for stack in body["stacks"])


def test_xml_without_the_process_is_refused(api: TestClient, process_id: str) -> None:
    other = BASELINE.read_text().replace("CUTI-L2-PERMINTAAN", "OTHER")

    response = api.post(f"/api/v1/processes/{process_id}/stacks", json={"xml": other})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PROCESS_NOT_IN_FILE"


def test_one_diff_can_be_run_without_tau_handling(api: TestClient, process_id: str) -> None:
    url = f"/api/v1/processes/{process_id}/diff"
    full = api.post(url, json={"to_xml": DRAFT.read_text()}).json()
    generic = api.post(url, json={"to_xml": DRAFT.read_text(), "stack_handling": "generic"}).json()

    def stack_types(diff: dict[str, list[dict[str, str]]]) -> list[str]:
        return [c["type"] for c in diff["changes"] if c["type"].startswith("STACK_")]

    assert stack_types(full) == ["STACK_TYPE_CHANGED"]
    assert stack_types(generic) == []
