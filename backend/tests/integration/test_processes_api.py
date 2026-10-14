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

SIMPLE_ERP = Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp"
P2P_FILE = "docs/bpmn/l2-procure-to-pay.bpmn"


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings=test_settings, embedder=FakeEmbedder())
    with local_client(app) as client:
        yield client


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    (root / "docs" / "bpmn").mkdir(parents=True)
    for path in SIMPLE_ERP.glob("l2-*.bpmn"):
        shutil.copy(path, root / "docs" / "bpmn" / path.name)
    (root / "node_modules" / "lib").mkdir(parents=True)
    shutil.copy(SIMPLE_ERP / "l1-core-processes.bpmn", root / "node_modules" / "lib" / "x.bpmn")
    return root


@pytest.fixture
def project_id(api: TestClient, repo: Path) -> str:
    response = api.post("/api/v1/projects", json={"name": "Shop", "root_path": str(repo)})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def add_p2p(api: TestClient, project_id: str) -> dict[str, object]:
    response = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": P2P_FILE, "bpmn_process_id": "P2P-L2-001"},
    )
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def p2p_xml(repo: Path) -> str:
    return (repo / P2P_FILE).read_text()


def test_bpmn_files_in_the_repo_are_listed_without_dependency_folders(
    api: TestClient, project_id: str
) -> None:
    items = api.get(f"/api/v1/projects/{project_id}/bpmn-files").json()["items"]

    paths = [item["path"] for item in items]
    assert P2P_FILE in paths
    assert not any("node_modules" in p for p in paths)
    p2p = next(item for item in items if item["path"] == P2P_FILE)
    assert p2p["processes"] == [{"id": "P2P-L2-001", "name": "Mini ERP"}]


def test_registering_a_process_stores_its_baseline(api: TestClient, project_id: str) -> None:
    process = add_p2p(api, project_id)

    assert process["name"] == "Mini ERP"
    assert process["source_path"] == P2P_FILE
    assert process["draft"] is None
    listed = api.get(f"/api/v1/projects/{project_id}/processes").json()["items"]
    assert [p["id"] for p in listed] == [process["id"]]


def test_same_process_twice_is_a_conflict(api: TestClient, project_id: str) -> None:
    first = add_p2p(api, project_id)

    again = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": P2P_FILE, "bpmn_process_id": "P2P-L2-001"},
    )

    assert again.status_code == 409
    assert again.json()["error"]["details"] == {"process_id": first["id"]}


def test_unknown_process_id_lists_what_the_file_contains(api: TestClient, project_id: str) -> None:
    response = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": P2P_FILE, "bpmn_process_id": "NOPE"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["details"]["available"] == ["P2P-L2-001"]


def test_paths_outside_the_project_are_refused(api: TestClient, project_id: str) -> None:
    response = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": "../../etc/passwd", "bpmn_process_id": "x"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PATH_OUTSIDE_PROJECT"


def test_graph_endpoint_returns_activities_and_gateway_rules(
    api: TestClient, project_id: str
) -> None:
    process = add_p2p(api, project_id)

    body = api.get(f"/api/v1/processes/{process['id']}/graph").json()

    keys = {a["key"] for a in body["activity_graph"]["activities"]}
    assert "PUR-PR-003" in keys
    rules = {r["element_id"]: r["rule_id"] for r in body["gateway_rules"]}
    assert rules["GW-P2P-APPROVED"] == "R2"


async def test_activity_graph_is_stored_as_nodes_and_rel_edges(
    api: TestClient, project_id: str, graph: Neo4jGraphStore
) -> None:
    process = add_p2p(api, project_id)

    result = await graph.read(
        """
        MATCH (:Process {id: $id})-[:HAS_VERSION]->(:ProcessVersion {kind: 'baseline'})
              -[:HAS_ACTIVITY]->(a:Activity)
        OPTIONAL MATCH (a)-[r:REL]->()
        RETURN count(DISTINCT a) AS activities, count(r) AS relations
        """,
        id=process["id"],
    )

    record = result.records[0]
    assert record["activities"] >= 18 and record["relations"] >= 20


def test_draft_round_trip_and_diff(api: TestClient, project_id: str, repo: Path) -> None:
    process = add_p2p(api, project_id)
    edited = p2p_xml(repo).replace(
        'name="Review purchase request"', 'name="Approve purchase request"'
    )

    saved = api.put(f"/api/v1/processes/{process['id']}/draft", json={"xml": edited})
    draft_xml = api.get(f"/api/v1/processes/{process['id']}/xml", params={"version": "draft"})
    diff = api.post(f"/api/v1/processes/{process['id']}/diff", json={"to_xml": edited})

    assert saved.status_code == 200 and saved.json()["draft"] is not None
    assert draft_xml.json()["xml"] == edited
    changes = diff.json()["changes"]
    assert [c["type"] for c in changes] == ["ACTIVITY_RENAMED"]
    assert changes[0]["checklist"][0]["layer"] == "ui"


def test_discarding_the_draft_keeps_the_baseline(
    api: TestClient, project_id: str, repo: Path
) -> None:
    process = add_p2p(api, project_id)
    api.put(f"/api/v1/processes/{process['id']}/draft", json={"xml": p2p_xml(repo)})

    discarded = api.delete(f"/api/v1/processes/{process['id']}/draft")

    assert discarded.json()["draft"] is None
    assert api.get(f"/api/v1/processes/{process['id']}/xml").status_code == 200


def test_draft_must_still_contain_the_process(api: TestClient, project_id: str, repo: Path) -> None:
    process = add_p2p(api, project_id)
    other = (repo / "docs" / "bpmn" / "l2-order-to-cash.bpmn").read_text()

    response = api.put(f"/api/v1/processes/{process['id']}/draft", json={"xml": other})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PROCESS_NOT_IN_FILE"


def test_broken_xml_in_a_diff_is_a_clear_error(api: TestClient, project_id: str) -> None:
    process = add_p2p(api, project_id)

    response = api.post(f"/api/v1/processes/{process['id']}/diff", json={"to_xml": "<oops"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "BPMN_INVALID_XML"


def test_deleting_the_project_removes_its_processes(api: TestClient, project_id: str) -> None:
    process = add_p2p(api, project_id)

    api.delete(f"/api/v1/projects/{project_id}")

    assert api.get(f"/api/v1/processes/{process['id']}").status_code == 404
