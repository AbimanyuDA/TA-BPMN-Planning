import io
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from app.main import create_app
from tests.fakes import ScriptedLLM, WordEmbedder, local_client
from tests.plan_script import answer
from tests.repo_factory import make_repo
from tests.unit.test_matcher import FakeEmbedder

pytestmark = pytest.mark.integration

P2P = Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp" / "l2-procure-to-pay.bpmn"


def with_budget_check(xml: str) -> str:
    """Inserts "Check budget" between "Submit purchase request" and "Review purchase request"."""
    xml = xml.replace(
        '<bpmn:sequenceFlow id="FLOW-P2P-003" sourceRef="PUR-PR-002" targetRef="PUR-PR-003" />',
        '<bpmn:sequenceFlow id="FLOW-P2P-003" sourceRef="PUR-PR-002" targetRef="PUR-PR-004" />'
        '<bpmn:sequenceFlow id="FLOW-P2P-003B" sourceRef="PUR-PR-004" targetRef="PUR-PR-003" />',
    )
    return xml.replace(
        '<bpmn:userTask id="PUR-PR-003"',
        '<bpmn:userTask id="PUR-PR-004" name="Check budget" />\n    <bpmn:userTask id="PUR-PR-003"',
        1,
    )


def client(settings: Settings, scripted: bool) -> TestClient:
    llm = ScriptedLLM(answer) if scripted else None
    app = create_app(
        settings=settings.model_copy(update={"google_api_key": None}),
        embedder=FakeEmbedder(),
        code_embedder=WordEmbedder(),
        llms={"fast": llm, "planner": llm, "reviewer": llm} if llm else None,
    )
    return local_client(app)


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    with client(test_settings, scripted=True) as c:
        yield c


def wait(api: TestClient, job_id: str) -> dict[str, Any]:
    for _ in range(400):
        state: dict[str, Any] = api.get(f"/api/v1/jobs/{job_id}").json()
        if state["status"] in ("done", "failed", "cancelled"):
            return state
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def set_up(api: TestClient, tmp_path: Path, *, draft: bool = True) -> str:
    project = api.post(
        "/api/v1/projects", json={"name": "ERP", "root_path": str(make_repo(tmp_path))}
    ).json()
    assert (
        wait(api, api.post(f"/api/v1/projects/{project['id']}/index").json()["id"])["status"]
        == "done"
    )
    process = api.post(
        f"/api/v1/projects/{project['id']}/processes",
        json={"xml": P2P.read_text(), "file_name": "p2p.bpmn", "bpmn_process_id": "P2P-L2-001"},
    ).json()
    api.post(
        f"/api/v1/processes/{process['id']}/mapping/links",
        json={
            "activity_id": "PUR-PR-002",
            "layer": "api",
            "target": {"kind": "route", "ref": "POST /purchase-requests/{}/{}"},
        },
    ).raise_for_status()
    if draft:
        api.put(
            f"/api/v1/processes/{process['id']}/draft",
            json={"xml": with_budget_check(P2P.read_text())},
        ).raise_for_status()
    return str(process["id"])


def test_a_plan_is_made_validated_stored_and_rendered(api: TestClient, tmp_path: Path) -> None:
    process_id = set_up(api, tmp_path)

    job = api.post(f"/api/v1/processes/{process_id}/plans", json={})
    assert job.status_code == 202, job.text
    state = wait(api, job.json()["id"])
    assert state["status"] == "done", state

    listing = api.get(f"/api/v1/processes/{process_id}/plans").json()
    assert [p["version"] for p in listing["items"]] == [1]
    plan = api.get(f"/api/v1/plans/{state['result']['plan_id']}").json()

    assert plan["status"] == "complete" and plan["language"] == "id"
    assert any(c["type"] == "INSERT_TASK" for c in plan["changes"])
    layers = [s["layer"] for s in plan["steps"]]
    assert layers == sorted(
        layers, key=["db", "state", "usecase", "api", "ui", "style", "test"].index
    )
    api_step = next(s for s in plan["steps"] if s["layer"] == "api")
    assert api_step["trust"] == "confirmed_baseline"  # it came from the confirmed link
    assert api_step["evidence"][0]["quote"]
    created = next(s for s in plan["steps"] if s["action"] == "CREATE")
    assert created["layer"] == "db" and created["target"]["path"].endswith("_budget_check.up.sql")
    assert {c["status"] for c in plan["checklist_coverage"]} <= {
        "addressed",
        "missing",
        "not_applicable",
    }
    assert plan["run"]["calls"] >= 5 and plan["run"]["trace"]
    # The table the linked handler's use case writes was shown to the planner, with its DDL.
    quotes = [e["quote"] for s in plan["steps"] for e in s["evidence"] if e["kind"] == "graph"]
    assert any("CREATE TABLE purchase_requests" in q for q in quotes)

    markdown = api.get(f"/api/v1/plans/{plan['id']}/markdown")
    assert markdown.status_code == 200
    assert markdown.text.startswith("# Rencana perubahan: ")
    assert "Langkah untuk menambah pemeriksaan anggaran." in markdown.text
    assert "## Langkah per service" in markdown.text and "### Database" in markdown.text

    archive = api.get(f"/api/v1/plans/{plan['id']}/export.zip")
    assert archive.status_code == 200 and archive.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(archive.content)).namelist()
    assert names[0] == "README.md" and "database.md" in names


def test_planning_needs_a_draft_with_changes(api: TestClient, tmp_path: Path) -> None:
    process_id = set_up(api, tmp_path, draft=False)

    response = api.post(f"/api/v1/processes/{process_id}/plans", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "NO_DRAFT"

    api.put(
        f"/api/v1/processes/{process_id}/draft", json={"xml": P2P.read_text()}
    ).raise_for_status()
    response = api.post(f"/api/v1/processes/{process_id}/plans", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "NO_CHANGES"


def test_planning_without_a_model_is_refused(
    graph: Neo4jGraphStore, test_settings: Settings, tmp_path: Path
) -> None:
    with client(test_settings, scripted=False) as api:
        process_id = set_up(api, tmp_path)

        response = api.post(f"/api/v1/processes/{process_id}/plans", json={})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "LLM_NOT_CONFIGURED"


async def test_deleting_a_process_deletes_its_plans(
    api: TestClient, tmp_path: Path, graph: Neo4jGraphStore
) -> None:
    process_id = set_up(api, tmp_path)
    wait(api, api.post(f"/api/v1/processes/{process_id}/plans", json={}).json()["id"])

    api.delete(f"/api/v1/processes/{process_id}").raise_for_status()

    result = await graph.read("MATCH (p:Plan) RETURN count(p) AS n")
    assert result.records[0]["n"] == 0


def test_an_undecided_pair_is_planned_and_noted_for_the_implementer(
    api: TestClient, tmp_path: Path
) -> None:
    process_id = set_up(api, tmp_path, draft=False)
    redrawn = (
        P2P.read_text()
        .replace('"PUR-PR-002"', '"Activity_1x2y3z"')
        .replace(">PUR-PR-002<", ">Activity_1x2y3z<")
        .replace('name="Submit purchase request"', 'name="Send the request for approval"')
    )
    api.put(f"/api/v1/processes/{process_id}/draft", json={"xml": redrawn}).raise_for_status()

    undecided = api.post(f"/api/v1/processes/{process_id}/plans", json={})
    assert undecided.status_code == 202, undecided.text
    first = wait(api, undecided.json()["id"])
    plan = api.get(f"/api/v1/plans/{first['result']['plan_id']}").json()
    notes = [n for n in plan["notices"] if n["kind"] == "unclear_match"]
    assert [n["element"] for n in notes] == ["Activity_1x2y3z"]
    markdown = api.get(f"/api/v1/plans/{plan['id']}/markdown").text
    assert "Send the request for approval" in markdown.split("## ", 4)[3]  # in the notes section

    decided = api.post(
        f"/api/v1/processes/{process_id}/plans",
        json={"confirmed": {"PUR-PR-002": "Activity_1x2y3z"}},
    )
    assert decided.status_code == 202, decided.text
    second = wait(api, decided.json()["id"])
    again = api.get(f"/api/v1/plans/{second['result']['plan_id']}").json()
    assert not [n for n in again["notices"] if n["kind"] == "unclear_match"]


def test_gateway_notes_are_validated(api: TestClient, tmp_path: Path) -> None:
    process_id = set_up(api, tmp_path)

    response = api.post(
        f"/api/v1/processes/{process_id}/plans",
        json={"gateway_notes": {"bad id with spaces": "note"}},
    )

    assert response.status_code == 422


def test_planning_the_same_thing_twice_spends_no_tokens_the_second_time(
    api: TestClient, tmp_path: Path
) -> None:
    process_id = set_up(api, tmp_path)
    first = wait(api, api.post(f"/api/v1/processes/{process_id}/plans", json={}).json()["id"])
    assert first["status"] == "done", first

    again = api.post(f"/api/v1/processes/{process_id}/plans", json={})

    assert again.status_code == 409
    error = again.json()["error"]
    assert error["code"] == "PLAN_UNCHANGED"
    assert error["details"] == {"plan_id": first["result"]["plan_id"], "version": 1}

    # Something the plan depends on changed: a new decision about the mapping.
    api.post(
        f"/api/v1/processes/{process_id}/mapping/not-applicable",
        json={"activity_id": "PUR-PR-002", "layer": "style", "reason": "No screen change."},
    ).raise_for_status()
    changed = api.post(f"/api/v1/processes/{process_id}/plans", json={})
    assert changed.status_code == 202, changed.text
    assert wait(api, changed.json()["id"])["status"] == "done"

    forced = api.post(f"/api/v1/processes/{process_id}/plans", json={"force": True})
    assert forced.status_code == 202, forced.text
