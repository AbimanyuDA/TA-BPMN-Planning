"""The BPMN a plan was made from, kept with the plan so its page can draw before and after even
after the draft has moved on (docs/plans/m18-plan-diagram.md)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from tests.integration.test_plans_api import P2P, client, set_up, wait, with_budget_check

pytestmark = pytest.mark.integration


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    with client(test_settings, scripted=True) as c:
        yield c


def make_plan(api: TestClient, process_id: str) -> str:
    state = wait(api, api.post(f"/api/v1/processes/{process_id}/plans", json={}).json()["id"])
    assert state["status"] == "done", state
    return str(state["result"]["plan_id"])


def test_a_plan_keeps_the_bpmn_it_was_made_from(api: TestClient, tmp_path: Path) -> None:
    process_id = set_up(api, tmp_path)
    plan_id = make_plan(api, process_id)
    planned = with_budget_check(P2P.read_text())
    api.put(
        f"/api/v1/processes/{process_id}/draft",
        json={"xml": planned.replace("Check budget", "Check the budget")},
    ).raise_for_status()

    response = api.get(f"/api/v1/plans/{plan_id}/bpmn")

    assert response.status_code == 200, response.text
    assert response.json() == {"before": P2P.read_text(), "after": planned}


def test_the_plan_changes_name_their_bpmn_elements(api: TestClient, tmp_path: Path) -> None:
    plan_id = make_plan(api, set_up(api, tmp_path))

    changes = api.get(f"/api/v1/plans/{plan_id}").json()["changes"]

    inserted = next(c for c in changes if c["type"] == "INSERT_TASK")
    assert inserted["new_key"] == "PUR-PR-004" and inserted["old_key"] is None


def test_an_unknown_plan_has_no_bpmn(api: TestClient) -> None:
    response = api.get("/api/v1/plans/nope/bpmn")

    assert response.status_code == 404


def test_an_older_plan_borrows_the_process_versions_while_they_match(
    api: TestClient, test_settings: Settings, tmp_path: Path
) -> None:
    process_id = set_up(api, tmp_path)
    plan_id = make_plan(api, process_id)

    async def forget() -> None:
        """Makes it a plan from before the BPMN was kept with it."""
        store = Neo4jGraphStore.from_settings(test_settings)
        try:
            await store.write(
                "MATCH (p:Plan {id: $id}) REMOVE p.bpmn_before, p.bpmn_after", id=plan_id
            )
        finally:
            await store.close()

    assert api.portal is not None
    api.portal.call(forget)
    url = f"/api/v1/plans/{plan_id}/bpmn"
    assert api.get(url).json() == {
        "before": P2P.read_text(),
        "after": with_budget_check(P2P.read_text()),
    }

    api.put(f"/api/v1/processes/{process_id}/draft", json={"xml": P2P.read_text() + " "})

    assert api.get(url).json() == {"before": P2P.read_text(), "after": None}
