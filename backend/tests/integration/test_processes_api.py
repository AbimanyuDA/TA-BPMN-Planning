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
    assert p2p["processes"] == [{"id": "P2P-L2-001", "name": "Mini ERP", "level": 2}]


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


def test_same_process_id_in_two_files_can_both_be_added(
    api: TestClient, project_id: str, repo: Path
) -> None:
    shutil.copy(repo / P2P_FILE, repo / "docs" / "bpmn" / "p2p-copy.bpmn")

    first = add_p2p(api, project_id)
    second = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": "docs/bpmn/p2p-copy.bpmn", "bpmn_process_id": "P2P-L2-001"},
    )

    assert second.status_code == 201, second.text
    assert second.json()["id"] != first["id"]


async def test_concurrent_draft_saves_leave_exactly_one_draft(
    api: TestClient, project_id: str, repo: Path, graph: Neo4jGraphStore
) -> None:
    import asyncio
    from datetime import UTC, datetime

    from app.bpmn.activity_graph import build_activity_graph
    from app.bpmn.parser import parse_bpmn
    from app.graphstore.processes import Neo4jProcessRepository
    from app.processes.models import ProcessVersion

    process = add_p2p(api, project_id)
    xml = p2p_xml(repo)
    activity_graph = build_activity_graph(parse_bpmn(xml.encode()).processes[0])
    repo_store = Neo4jProcessRepository(graph)
    now = datetime.now(UTC)

    await asyncio.gather(
        *(
            repo_store.save_draft(
                str(process["id"]),
                ProcessVersion(
                    id=f"draft-{n}", kind="draft", xml_hash="h", created_at=now, updated_at=now
                ),
                xml,
                activity_graph,
            )
            for n in range(6)
        )
    )

    drafts = await graph.read(
        "MATCH (:Process {id: $id})-[:HAS_VERSION]->(v:ProcessVersion {kind: 'draft'}) "
        "RETURN count(v) AS n",
        id=process["id"],
    )
    assert drafts.records[0]["n"] == 1
    listed = api.get(f"/api/v1/projects/{project_id}/processes").json()["items"]
    assert len(listed) == 1


def test_parser_warnings_reach_the_diff(api: TestClient, project_id: str, repo: Path) -> None:
    process = add_p2p(api, project_id)
    edited = (
        p2p_xml(repo)
        .replace(
            '<bpmn:exclusiveGateway id="GW-P2P-APPROVED"',
            '<bpmn:complexGateway id="GW-P2P-APPROVED"',
        )
        .replace(
            "<bpmn:outgoing>FLOW-P2P-006</bpmn:outgoing></bpmn:exclusiveGateway>",
            "<bpmn:outgoing>FLOW-P2P-006</bpmn:outgoing></bpmn:complexGateway>",
        )
    )

    body = api.post(f"/api/v1/processes/{process['id']}/diff", json={"to_xml": edited}).json()

    assert any("complexGateway" in w for w in body["warnings"])


def test_symlinked_bpmn_files_are_not_followed(
    api: TestClient, project_id: str, repo: Path
) -> None:
    (repo / "docs" / "bpmn" / "zero.bpmn").symlink_to("/dev/zero")

    items = api.get(f"/api/v1/projects/{project_id}/bpmn-files").json()["items"]

    assert "docs/bpmn/zero.bpmn" not in [item["path"] for item in items]


def test_latin1_file_is_registered_and_served_as_utf8(
    api: TestClient, project_id: str, repo: Path
) -> None:
    latin = (
        '<?xml version="1.0" encoding="ISO-8859-1"?>'
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">'
        '<bpmn:process id="CAFE"><bpmn:task id="T" name="Café order" /></bpmn:process>'
        "</bpmn:definitions>"
    )
    (repo / "docs" / "bpmn" / "cafe.bpmn").write_bytes(latin.encode("latin-1"))

    created = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": "docs/bpmn/cafe.bpmn", "bpmn_process_id": "CAFE"},
    )

    assert created.status_code == 201, created.text
    xml = api.get(f"/api/v1/processes/{created.json()['id']}/xml").json()["xml"]
    assert "Café order" in xml


def test_nul_byte_in_a_path_is_a_clear_error(api: TestClient, project_id: str) -> None:
    response = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": "docs/\u0000x.bpmn", "bpmn_process_id": "x"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PATH_NOT_USABLE"


def test_oversized_request_is_refused_before_parsing(api: TestClient, project_id: str) -> None:
    process = add_p2p(api, project_id)

    response = api.post(
        f"/api/v1/processes/{process['id']}/diff",
        content=b'{"to_xml": "' + b"a" * (9 * 1024 * 1024) + b'"}',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413


def test_a_process_gets_a_level_that_can_be_corrected(api: TestClient, project_id: str) -> None:
    process = add_p2p(api, project_id)

    assert process["level"] == 2  # from the file name l2-procure-to-pay.bpmn

    response = api.patch(f"/api/v1/processes/{process['id']}", json={"level": 3})
    assert response.status_code == 200, response.text
    assert response.json()["level"] == 3
    listed = api.get(f"/api/v1/projects/{project_id}/processes").json()["items"]
    assert listed[0]["level"] == 3

    cleared = api.patch(f"/api/v1/processes/{process['id']}", json={"level": None}).json()
    assert cleared["level"] is None
    assert api.patch(f"/api/v1/processes/{process['id']}", json={"level": 4}).status_code == 422


def test_a_level_given_when_adding_wins_over_the_detected_one(
    api: TestClient, project_id: str
) -> None:
    response = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": P2P_FILE, "bpmn_process_id": "P2P-L2-001", "level": 1},
    )

    assert response.status_code == 201, response.text
    assert response.json()["level"] == 1


def test_the_process_map_links_call_activities_to_registered_processes(
    api: TestClient, project_id: str
) -> None:
    from tests.bpmn_builder import bpmn

    parent = bpmn(
        [
            ("S", "startEvent", "Mulai"),
            ("C", "callActivity", "Pengadaan", {"calledElement": "P2P-L2-001"}),
            ("X", "callActivity", "Penjualan", {"calledElement": "O2C-L1"}),
            ("E", "endEvent", "Selesai"),
        ],
        [("S", "C"), ("C", "X"), ("X", "E")],
        process_id="APP-L0",
    ).decode()
    child = add_p2p(api, project_id)
    added = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"xml": parent, "file_name": "l0-app.bpmn", "bpmn_process_id": "APP-L0"},
    )
    assert added.status_code == 201, added.text

    body = api.get(f"/api/v1/projects/{project_id}/process-map").json()

    assert {p["id"] for p in body["processes"]} == {child["id"], added.json()["id"]}
    links = {(link["element_name"], link["to_process"]) for link in body["links"]}
    assert links == {("Pengadaan", child["id"]), ("Penjualan", None)}


def test_a_new_process_plans_the_design_against_its_start_and_end(
    api: TestClient, project_id: str, repo: Path
) -> None:
    response = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"source_path": P2P_FILE, "bpmn_process_id": "P2P-L2-001", "new": True},
    )
    assert response.status_code == 201, response.text
    process = response.json()
    assert process["draft"] is not None

    baseline = api.get(f"/api/v1/processes/{process['id']}/graph").json()
    draft = api.get(f"/api/v1/processes/{process['id']}/graph?version=draft").json()
    kinds = {a["type"] for a in baseline["activity_graph"]["activities"]}
    assert kinds <= {"startEvent", "endEvent"}
    assert len(draft["activity_graph"]["activities"]) > len(
        baseline["activity_graph"]["activities"]
    )
    assert api.get(f"/api/v1/processes/{process['id']}/xml?version=draft").json()["xml"] == p2p_xml(
        repo
    )
