import asyncio
import shutil
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import Neo4jGraphStore
from app.main import create_app
from tests.fakes import WordEmbedder, local_client
from tests.repo_factory import SECRET, make_repo
from tests.unit.test_matcher import FakeEmbedder

pytestmark = pytest.mark.integration


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings=test_settings, embedder=FakeEmbedder(), code_embedder=WordEmbedder())
    with local_client(app) as client:
        yield client


@pytest.fixture
def project_id(api: TestClient, tmp_path: Path) -> str:
    response = api.post(
        "/api/v1/projects", json={"name": "ERP", "root_path": str(make_repo(tmp_path))}
    )
    return str(response.json()["id"])


def index(api: TestClient, project_id: str) -> dict[str, object]:
    job = api.post(f"/api/v1/projects/{project_id}/index")
    assert job.status_code == 202, job.text
    job_id = job.json()["id"]
    for _ in range(200):
        state = api.get(f"/api/v1/jobs/{job_id}").json()
        if state["status"] in ("done", "failed", "cancelled"):
            assert state["status"] == "done", state
            return state  # type: ignore[no-any-return]
        time.sleep(0.05)
    raise AssertionError("indexing did not finish")


def test_index_reports_stats_per_layer_and_links(api: TestClient, project_id: str) -> None:
    job = index(api, project_id)

    stats = job["result"]["stats"]  # type: ignore[index]
    assert stats["by_layer"]["api"] >= 2 and stats["by_layer"]["ui"] >= 2
    assert stats["skipped"]["secret"] >= 2 and stats["redacted_secrets"] >= 1
    assert stats["links"]["routes"] == 3
    status = api.get(f"/api/v1/projects/{project_id}/index").json()
    assert status["snapshot"]["status"] == "ready"
    assert status["job"]["status"] == "done"


def test_search_finds_code_by_plain_words(api: TestClient, project_id: str) -> None:
    index(api, project_id)

    hits = api.get(
        f"/api/v1/projects/{project_id}/search", params={"q": "submit purchase request"}
    ).json()["hits"]

    top = [(h["path"], h["symbol"]) for h in hits[:5]]
    assert ("backend/internal/purchasing/application/service.go", "SubmitPurchaseRequest") in top
    assert all(h["fulltext_rank"] or h["vector_rank"] for h in hits)


def test_search_can_be_limited_to_a_layer(api: TestClient, project_id: str) -> None:
    index(api, project_id)

    hits = api.get(
        f"/api/v1/projects/{project_id}/search", params={"q": "purchase request", "layer": "ui"}
    ).json()["hits"]

    assert hits and {h["layer"] for h in hits} == {"ui"}


async def test_cross_layer_links_are_stored_in_the_graph(
    api: TestClient, project_id: str, graph: Neo4jGraphStore
) -> None:
    index(api, project_id)

    result = await graph.read(
        """
        MATCH (ui:Symbol {name: 'PurchaseRequestPanel'})-[:REQUESTS]->(route:ApiRoute)
              -[:HANDLED_BY]->(handler:Symbol)
        WHERE route.method = 'POST' AND route.path = '/purchase-requests/{}/{}'

        MATCH (handler)-[:CALLS]->(usecase:Symbol)-[:CALLS]->(store:Symbol)-[:WRITES]->(t:DbTable)
        RETURN handler.name AS handler, usecase.name AS usecase, t.name AS table
        """
    )
    rows = {(r["handler"], r["usecase"], r["table"]) for r in result.records}
    assert ("prAction", "SubmitPurchaseRequest", "purchase_requests") in rows


async def test_secrets_never_reach_the_database(
    api: TestClient, project_id: str, graph: Neo4jGraphStore
) -> None:
    index(api, project_id)

    result = await graph.read(
        "MATCH (c:Chunk) WHERE c.text CONTAINS $secret RETURN count(c) AS n", secret=SECRET
    )
    assert result.records[0]["n"] == 0


def test_reindex_reuses_vectors_and_keeps_one_snapshot(api: TestClient, project_id: str) -> None:
    first = index(api, project_id)
    second = index(api, project_id)

    stats = second["result"]["stats"]  # type: ignore[index]
    assert stats["reused_vectors"] == stats["chunks"]
    assert second["result"]["snapshot_id"] != first["result"]["snapshot_id"]  # type: ignore[index]
    snapshot = api.get(f"/api/v1/projects/{project_id}/index").json()["snapshot"]
    assert snapshot["id"] == second["result"]["snapshot_id"]  # type: ignore[index]


def test_search_before_indexing_says_what_to_do(api: TestClient, project_id: str) -> None:
    response = api.get(f"/api/v1/projects/{project_id}/search", params={"q": "x"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INDEX_MISSING"


def test_second_index_while_one_runs_is_refused(api: TestClient, project_id: str) -> None:
    first = api.post(f"/api/v1/projects/{project_id}/index")
    second = api.post(f"/api/v1/projects/{project_id}/index")

    assert first.status_code == 202
    assert second.status_code in (202, 409)
    if second.status_code == 409:
        assert second.json()["error"]["details"]["job_id"] == first.json()["id"]
    index_done = api.get(f"/api/v1/jobs/{first.json()['id']}")
    assert index_done.status_code == 200


async def test_deleting_the_project_removes_its_index(
    api: TestClient, project_id: str, graph: Neo4jGraphStore
) -> None:
    index(api, project_id)

    api.delete(f"/api/v1/projects/{project_id}")

    result = await graph.read(
        "MATCH (n) WHERE n:Chunk OR n:Symbol OR n:File OR n:Snapshot RETURN count(n) AS n"
    )
    assert result.records[0]["n"] == 0


def test_a_missing_or_empty_folder_keeps_the_previous_index(
    api: TestClient, project_id: str, tmp_path: Path
) -> None:
    first = index(api, project_id)
    root = tmp_path / "erp"
    root.rename(tmp_path / "moved")

    job = api.post(f"/api/v1/projects/{project_id}/index").json()
    for _ in range(200):
        state = api.get(f"/api/v1/jobs/{job['id']}").json()
        if state["status"] != "running" and state["status"] != "queued":
            break
        time.sleep(0.05)

    assert state["status"] == "failed" and "not there any more" in state["error"]
    snapshot = api.get(f"/api/v1/projects/{project_id}/index").json()["snapshot"]
    assert snapshot["id"] == first["result"]["snapshot_id"]  # type: ignore[index]

    (tmp_path / "moved").rename(root)
    for child in root.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    empty = api.post(f"/api/v1/projects/{project_id}/index").json()
    for _ in range(200):
        state = api.get(f"/api/v1/jobs/{empty['id']}").json()
        if state["status"] not in ("running", "queued"):
            break
        time.sleep(0.05)
    assert state["status"] == "failed" and "No files to index" in state["error"]


async def test_search_finds_hits_however_many_other_projects_share_the_index(
    api: TestClient, graph: Neo4jGraphStore, tmp_path: Path
) -> None:
    snapshots = []
    for n in range(3):
        root = make_repo(tmp_path / f"copy{n}")
        project = api.post("/api/v1/projects", json={"name": f"ERP {n}", "root_path": str(root)})
        state = index(api, project.json()["id"])
        snapshots.append(state["result"]["snapshot_id"])  # type: ignore[index]

    # A fetch factor of 1 makes the first page mostly other projects' chunks.
    repo = Neo4jCodeRepository(graph, fetch_factor=1)
    hits = await repo.fulltext(snapshots[0], "purchase request", "db", 3)
    (vector,) = WordEmbedder().embed(["purchase request status"])
    nearest = await repo.vector(snapshots[0], [float(x) for x in vector], "db", 3)

    assert len(hits) == 3
    assert len(nearest) == 3 and {h.layer for h in nearest} == {"db"}


async def test_deleting_a_project_while_it_indexes_leaves_nothing_behind(
    api: TestClient, project_id: str, graph: Neo4jGraphStore
) -> None:
    assert api.post(f"/api/v1/projects/{project_id}/index").status_code == 202

    assert api.delete(f"/api/v1/projects/{project_id}").status_code == 204

    await asyncio.sleep(0.5)
    result = await graph.read(
        "MATCH (n) WHERE n:Snapshot OR n:File OR n:Symbol OR n:Chunk RETURN count(n) AS n"
    )
    assert result.records[0]["n"] == 0


async def test_table_definitions_find_every_alter_and_keep_the_latest(
    api: TestClient, tmp_path: Path, graph: Neo4jGraphStore
) -> None:
    root = make_repo(tmp_path)
    migrations = root / "backend" / "migrations"
    (migrations / "000002_lower.up.sql").write_text(
        "alter table purchase_requests add column note text;\n"
    )
    (migrations / "000003_archive.up.sql").write_text(
        "CREATE TABLE purchase_requests_archive (id uuid);\n"
        "ALTER TABLE purchase_requests_archive ADD COLUMN moved_at timestamptz;\n"
    )
    for n in range(4, 14):
        (migrations / f"{n:06d}_step.up.sql").write_text(
            f"ALTER TABLE purchase_requests ADD COLUMN c{n} int;\n"
        )
    (migrations / "000013_step.down.sql").write_text(
        "ALTER TABLE purchase_requests DROP COLUMN c13;\n"
    )
    project = api.post("/api/v1/projects", json={"name": "ERP", "root_path": str(root)}).json()
    state = index(api, project["id"])
    store = "backend/internal/purchasing/adapter/postgres/store.go"

    hits = await Neo4jCodeRepository(graph).table_definitions(
        state["result"]["snapshot_id"],
        [(store, 14)],  # type: ignore[index]
    )

    paths = [h.path.rsplit("/", 1)[-1] for h in hits]
    assert "000001_purchasing.up.sql" in paths  # the CREATE TABLE
    assert "000013_step.up.sql" in paths and "000012_step.up.sql" in paths  # the latest alters
    assert "000003_archive.up.sql" not in paths and "000013_step.down.sql" not in paths
    assert "000004_step.up.sql" not in paths  # older alters beyond the per-table cap
