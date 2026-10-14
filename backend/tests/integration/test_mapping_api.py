import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agents.mapper.prompts import MapperAnswer, Pick
from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from app.main import create_app
from tests.fakes import ScriptedLLM, WordEmbedder, local_client
from tests.repo_factory import make_repo
from tests.unit.test_matcher import FakeEmbedder

pytestmark = pytest.mark.integration

P2P = Path(__file__).parents[1] / "fixtures" / "bpmn" / "simple-erp" / "l2-procure-to-pay.bpmn"
HANDLER_ROUTE = "POST /purchase-requests/{}/{}"


def pick_everything(schema: Any, messages: list[Any]) -> MapperAnswer:
    """A model that accepts every candidate: shows what retrieval found, unfiltered."""
    ids = re.findall(r"^\[(c\d+)\]", messages[-1].content, flags=re.MULTILINE)
    return MapperAnswer(
        picks=[Pick(candidate=i, confidence=0.8, reason="looks right") for i in ids]
    )


def make_client(test_settings: Settings, llm: Any = None) -> TestClient:
    app = create_app(
        settings=test_settings,
        embedder=FakeEmbedder(),
        code_embedder=WordEmbedder(),
        llms={"fast": llm} if llm else None,
    )
    return local_client(app)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path)


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    with make_client(test_settings.model_copy(update={"google_api_key": None})) as client:
        yield client


def wait(api: TestClient, job: dict[str, Any]) -> dict[str, Any]:
    for _ in range(400):
        state: dict[str, Any] = api.get(f"/api/v1/jobs/{job['id']}").json()
        if state["status"] in ("done", "failed", "cancelled"):
            return state
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def setup_project(api: TestClient, repo: Path, *, index: bool = True) -> tuple[str, str]:
    project = api.post("/api/v1/projects", json={"name": "ERP", "root_path": str(repo)}).json()
    process = api.post(
        f"/api/v1/projects/{project['id']}/processes",
        json={
            "xml": P2P.read_text(),
            "file_name": "l2-procure-to-pay.bpmn",
            "bpmn_process_id": "P2P-L2-001",
        },
    )
    assert process.status_code == 201, process.text
    if index:
        job = api.post(f"/api/v1/projects/{project['id']}/index").json()
        assert wait(api, job)["status"] == "done"
    return project["id"], process.json()["id"]


def layer(mapping: dict[str, Any], task: str, name: str) -> dict[str, Any]:
    activity = next(a for a in mapping["activities"] if a["id"] == task)
    return next(lv for lv in activity["layers"] if lv["layer"] == name)  # type: ignore[no-any-return]


def test_mapping_starts_empty_for_every_task(api: TestClient, repo: Path) -> None:
    _, process_id = setup_project(api, repo)

    mapping = api.get(f"/api/v1/processes/{process_id}/mapping").json()

    assert len(mapping["activities"]) == 13
    assert mapping["summary"] == {
        "activities": 13,
        "decided": 0,
        "total": 91,
        "suggested": 0,
        "stale": 0,
    }
    assert mapping["snapshot_id"] and mapping["model"] is None and mapping["job"] is None


def test_manual_link_resolves_to_the_handler(api: TestClient, repo: Path) -> None:
    project_id, process_id = setup_project(api, repo)
    options = api.get(
        f"/api/v1/projects/{project_id}/targets", params={"q": "purchase-requests", "layer": "api"}
    ).json()["items"]
    assert HANDLER_ROUTE in [o["target"]["ref"] for o in options]

    created = api.post(
        f"/api/v1/processes/{process_id}/mapping/links",
        json={
            "activity_id": "PUR-PR-002",
            "layer": "api",
            "target": {"kind": "route", "ref": "post /purchase-requests/{id}/{action}"},
        },
    )

    assert created.status_code == 201, created.text
    link = created.json()
    assert link["target"]["ref"] == HANDLER_ROUTE
    assert link["location"]["symbol"] == "prAction" and not link["stale"]
    assert (
        layer(api.get(f"/api/v1/processes/{process_id}/mapping").json(), "PUR-PR-002", "api")[
            "state"
        ]
        == "confirmed"
    )


def test_unknown_code_and_missing_index_are_clear_errors(api: TestClient, repo: Path) -> None:
    _, process_id = setup_project(api, repo, index=False)
    body = {
        "activity_id": "PUR-PR-002",
        "layer": "db",
        "target": {"kind": "table", "ref": "purchase_requests"},
    }

    missing = api.post(f"/api/v1/processes/{process_id}/mapping/links", json=body)
    assert missing.status_code == 409 and missing.json()["error"]["code"] == "INDEX_MISSING"

    invalid = api.post(
        f"/api/v1/processes/{process_id}/mapping/links",
        json={**body, "layer": "config"},
    )
    assert invalid.status_code == 422


def test_suggest_without_a_model_uses_trace_ids_only(api: TestClient, repo: Path) -> None:
    _, process_id = setup_project(api, repo)

    job = api.post(
        f"/api/v1/processes/{process_id}/mapping/suggest", json={"activity_ids": ["PUR-PR-002"]}
    )
    assert job.status_code == 202
    state = wait(api, job.json())

    assert state["status"] == "done", state
    assert state["result"]["checked_by_model"] is False
    mapping = api.get(f"/api/v1/processes/{process_id}/mapping").json()
    api_layer = layer(mapping, "PUR-PR-002", "api")
    assert api_layer["state"] == "suggested"
    assert {link["source"] for link in api_layer["links"]} == {"trace"}
    assert mapping["job"]["id"] == state["id"]


def test_suggest_with_a_model_follows_the_code_graph(
    graph: Neo4jGraphStore, test_settings: Settings, repo: Path
) -> None:
    llm = ScriptedLLM(pick_everything)
    with make_client(test_settings, llm) as api:
        _, process_id = setup_project(api, repo)

        state = wait(
            api,
            api.post(
                f"/api/v1/processes/{process_id}/mapping/suggest",
                json={"activity_ids": ["PUR-PR-002"]},
            ).json(),
        )
        mapping = api.get(f"/api/v1/processes/{process_id}/mapping").json()

    assert state["status"] == "done" and state["result"]["checked_by_model"] is True
    assert state["result"]["usage"]["calls"] == 1 and state["result"]["prompt"] == "mapper/1"
    refs = {
        name: {link["target"]["ref"] for link in layer(mapping, "PUR-PR-002", name)["links"]}
        for name in ("ui", "api", "usecase", "db", "test")
    }
    assert HANDLER_ROUTE in refs["api"]
    assert (
        "backend/internal/purchasing/application/service.go::SubmitPurchaseRequest"
        in refs["usecase"]
    )
    assert "purchase_requests" in refs["db"]
    assert (
        "frontend/features/purchasing/purchase-request-panel.tsx::PurchaseRequestPanel"
        in refs["ui"]
    )
    prompt = llm.calls[0][-1].content
    assert 'Step: PUR-PR-002 "Submit purchase request"' in prompt


def test_confirmed_links_survive_a_reindex_and_go_stale_when_code_goes(
    api: TestClient, repo: Path
) -> None:
    project_id, process_id = setup_project(api, repo)
    service = repo / "backend/internal/purchasing/application/service.go"
    api.post(
        f"/api/v1/processes/{process_id}/mapping/links",
        json={
            "activity_id": "PUR-PR-003",
            "layer": "usecase",
            "target": {
                "kind": "symbol",
                "ref": "backend/internal/purchasing/application/service.go::ApprovePurchaseRequest",
            },
        },
    ).raise_for_status()

    text = service.read_text()
    service.write_text(text[: text.index("// ApprovePurchaseRequest")])
    assert wait(api, api.post(f"/api/v1/projects/{project_id}/index").json())["status"] == "done"

    mapping = api.get(f"/api/v1/processes/{process_id}/mapping").json()
    link = layer(mapping, "PUR-PR-003", "usecase")["links"][0]
    assert link["status"] == "confirmed" and link["stale"] and link["location"] is None
    assert mapping["summary"]["stale"] == 1


def test_export_import_and_cascade_delete(
    api: TestClient, repo: Path, graph: Neo4jGraphStore
) -> None:
    _, process_id = setup_project(api, repo)
    api.post(
        f"/api/v1/processes/{process_id}/mapping/not-applicable",
        json={"activity_id": "PUR-PO-002", "layer": "ui", "reason": "Runs without a screen"},
    ).raise_for_status()
    exported = api.get(f"/api/v1/processes/{process_id}/mapping/export").json()
    assert exported["format"] == "bpmn-change-planner/mapping"
    assert exported["exemptions"][0]["activity_id"] == "PUR-PO-002"

    api.delete(
        f"/api/v1/processes/{process_id}/mapping/not-applicable/PUR-PO-002/ui"
    ).raise_for_status()
    result = api.post(f"/api/v1/processes/{process_id}/mapping/import", json=exported).json()
    assert result == {"links": 0, "exemptions": 1, "skipped_activities": []}

    assert api.delete(f"/api/v1/processes/{process_id}").status_code == 204


async def test_deleting_a_process_removes_its_mapping(
    api: TestClient, repo: Path, graph: Neo4jGraphStore
) -> None:
    _, process_id = setup_project(api, repo)
    api.post(
        f"/api/v1/processes/{process_id}/mapping/not-applicable",
        json={"activity_id": "PUR-PO-002", "layer": "ui", "reason": "Runs without a screen"},
    ).raise_for_status()

    api.delete(f"/api/v1/processes/{process_id}").raise_for_status()

    result = await graph.read("MATCH (n:TraceLink|LayerExemption) RETURN count(n) AS n")
    assert result.records[0]["n"] == 0


def test_llm_status_never_returns_keys(api: TestClient) -> None:
    roles = api.get("/api/v1/llm/status").json()["roles"]

    assert {r["role"] for r in roles} == {"fast", "planner", "reviewer"}
    assert all(not r["ready"] and "GOOGLE_API_KEY" in r["problem"] for r in roles)
    checked = api.post("/api/v1/llm/check").json()["roles"]
    assert all(not r["ok"] for r in checked)


def test_a_task_cited_only_in_the_store_reaches_its_route(
    graph: Neo4jGraphStore, test_settings: Settings, repo: Path
) -> None:
    store = repo / "backend/internal/purchasing/adapter/postgres/store.go"
    store.write_text(
        store.read_text().replace(
            "func (s Store) Insert(",
            "// Insert writes the receipt (PUR-GR-002).\nfunc (s Store) Insert(",
        )
    )
    with make_client(test_settings, ScriptedLLM(pick_everything)) as api:
        _, process_id = setup_project(api, repo)
        wait(
            api,
            api.post(
                f"/api/v1/processes/{process_id}/mapping/suggest",
                json={"activity_ids": ["PUR-GR-002"]},
            ).json(),
        )
        mapping = api.get(f"/api/v1/processes/{process_id}/mapping").json()

    refs = {
        link["target"]["ref"]
        for lv in next(a for a in mapping["activities"] if a["id"] == "PUR-GR-002")["layers"]
        for link in lv["links"]
    }
    assert "backend/internal/purchasing/application/service.go::CreatePurchaseRequest" in refs
    assert "POST /purchase-requests" in refs
