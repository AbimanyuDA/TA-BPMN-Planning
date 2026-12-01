from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from tests.integration.test_plans_api import client, set_up

pytestmark = pytest.mark.integration


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    with client(test_settings, scripted=True) as c:
        yield c


def test_the_indexed_files_and_their_text_can_be_browsed(api: TestClient, tmp_path: Path) -> None:
    process_id = set_up(api, tmp_path, draft=False)
    project_id = api.get(f"/api/v1/processes/{process_id}").json()["project_id"]

    listing = api.get(f"/api/v1/projects/{project_id}/files").json()
    paths = {f["path"]: f["layer"] for f in listing["files"]}
    handler = next(p for p in paths if p.endswith("handler.go"))
    assert paths[handler] == "api" and listing["snapshot_id"]

    content = api.get(f"/api/v1/projects/{project_id}/files/content", params={"path": handler})
    assert content.status_code == 200, content.text
    body = content.json()
    assert body["path"] == handler and body["lines"][0][0] == 1
    assert any("func " in text for _, text in body["lines"])


def test_only_indexed_files_can_be_read(api: TestClient, tmp_path: Path) -> None:
    process_id = set_up(api, tmp_path, draft=False)
    project_id = api.get(f"/api/v1/processes/{process_id}").json()["project_id"]

    for path in ("../../etc/passwd", ".env", "not/there.go"):
        response = api.get(f"/api/v1/projects/{project_id}/files/content", params={"path": path})
        assert response.status_code == 404, path
