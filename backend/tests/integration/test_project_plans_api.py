import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from tests.integration.test_plans_api import P2P, client, set_up, wait

pytestmark = pytest.mark.integration


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    with client(test_settings, scripted=True) as c:
        yield c


def _add(api: TestClient, project_id: str, file_name: str, draft: str | None) -> str:
    process = api.post(
        f"/api/v1/projects/{project_id}/processes",
        json={"xml": P2P.read_text(), "file_name": file_name, "bpmn_process_id": "P2P-L2-001"},
    ).json()
    if draft is not None:
        api.put(f"/api/v1/processes/{process['id']}/draft", json={"xml": draft}).raise_for_status()
    return str(process["id"])


def _plan_all(api: TestClient, project_id: str) -> dict[str, object]:
    job = api.post(f"/api/v1/projects/{project_id}/project-plans")
    assert job.status_code == 202, job.text
    state = wait(api, job.json()["id"])
    assert state["status"] == "done", state
    plan: dict[str, object] = api.get(
        f"/api/v1/project-plans/{state['result']['project_plan_id']}"
    ).json()
    return plan


async def test_planning_the_project_plans_each_changed_process_once(
    api: TestClient,
    tmp_path: Path,
    graph: Neo4jGraphStore,
) -> None:
    changed = set_up(api, tmp_path)
    project_id = api.get(f"/api/v1/processes/{changed}").json()["project_id"]
    untouched = _add(api, project_id, "copy.bpmn", None)
    same = _add(api, project_id, "same.bpmn", P2P.read_text())

    first = _plan_all(api, project_id)
    outcome = {i["process_id"]: i for i in first["items"]}  # type: ignore[attr-defined]

    assert outcome[changed]["outcome"] == "planned" and outcome[changed]["plan_id"]
    assert outcome[untouched]["outcome"] == "no_draft"
    assert outcome[same]["outcome"] == "no_changes"
    assert first["version"] == 1

    # Nothing changed: the process plan is reused, no model is asked again.
    second = _plan_all(api, project_id)
    again = {i["process_id"]: i for i in second["items"]}  # type: ignore[attr-defined]
    assert again[changed]["outcome"] == "reused"
    assert again[changed]["plan_id"] == outcome[changed]["plan_id"]
    assert second["version"] == 2
    assert len(api.get(f"/api/v1/processes/{changed}/plans").json()["items"]) == 1

    markdown = api.get(f"/api/v1/project-plans/{first['id']}/markdown")
    assert markdown.status_code == 200 and markdown.text.startswith("# Rencana proyek v1: ")
    assert "## Database" in markdown.text and "#### P2P-L2-001/S" in markdown.text
    archive = api.get(f"/api/v1/project-plans/{first['id']}/export.zip")
    assert archive.status_code == 200
    assert archive.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(archive.content)).namelist()
    assert names[0] == "README.md" and "database.md" in names

    listing = api.get(f"/api/v1/projects/{project_id}/project-plans").json()
    assert [p["version"] for p in listing["items"]] == [2, 1]
    history = api.get(f"/api/v1/projects/{project_id}/plans").json()["items"]
    assert [(h["process_id"], h["version"]) for h in history] == [(changed, 1)]
    assert history[0]["process_name"]

    api.delete(f"/api/v1/projects/{project_id}").raise_for_status()
    result = await graph.read("MATCH (p:ProjectPlan) RETURN count(p) AS n")
    assert result.records[0]["n"] == 0
