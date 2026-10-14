from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.graphstore.driver import Neo4jGraphStore
from tests.integration.test_plans_api import P2P, api, set_up, wait, with_budget_check

pytestmark = pytest.mark.integration
__all__ = ["api"]  # the fixture, shared with the plan tests


def first_plan(api: TestClient, tmp_path: Path) -> dict[str, Any]:
    process_id = set_up(api, tmp_path)
    state = wait(api, api.post(f"/api/v1/processes/{process_id}/plans", json={}).json()["id"])
    assert state["status"] == "done", state
    return dict(api.get(f"/api/v1/plans/{state['result']['plan_id']}").json())


def kept(step: dict[str, Any]) -> tuple[Any, ...]:
    """What a kept step must still say; ids are numbered again in every version."""
    return (
        step["layer"],
        step["action"],
        step["target"],
        step["title"],
        step["description"],
        step["code_sketch"],
        step["acceptance_criteria"],
        [(e["path"], e["start_line"], e["quote"]) for e in step["evidence"]],
    )


def say(api: TestClient, plan_id: str, content: str) -> dict[str, Any]:
    response = api.post(f"/api/v1/plans/{plan_id}/messages", json={"content": content})
    assert response.status_code == 202, response.text
    posted = response.json()
    assert posted["message"]["role"] == "user" and posted["message"]["content"] == content
    return wait(api, posted["job"]["id"])


def test_a_question_is_answered_without_a_new_version(api: TestClient, tmp_path: Path) -> None:
    plan = first_plan(api, tmp_path)

    state = say(api, plan["id"], "Kenapa ada migrasi baru?")

    assert state["status"] == "done" and state["result"]["intent"] == "question"
    thread = api.get(f"/api/v1/plans/{plan['id']}/messages").json()
    asked, reply = thread["items"]
    assert (asked["role"], reply["role"]) == ("user", "assistant")
    assert reply["intent"] == "question" and reply["step_ids"] == ["S1"]
    assert reply["plan_version"] == 1 and reply["created_plan_id"] is None
    listing = api.get(f"/api/v1/processes/{plan['process_id']}/plans").json()
    assert [p["version"] for p in listing["items"]] == [1]


def test_a_change_request_makes_the_next_version(api: TestClient, tmp_path: Path) -> None:
    plan = first_plan(api, tmp_path)
    rule = "Tolak pengajuan bila anggaran habis"

    state = say(api, plan["id"], rule)

    assert state["status"] == "done", state
    assert state["result"]["intent"] == "revise" and state["result"]["version"] == 2
    revised = api.get(f"/api/v1/plans/{state['result']['plan_id']}").json()
    assert revised["parent_version"] == 1
    assert revised["constraints"] == [rule] and rule in revised["user_constraints"]
    assert revised["revision"]["layers"] == ["api"]
    assert revised["request"] == plan["request"]
    assert revised["run"]["trace"][0]["node"] == "classify"
    assert revised["run"]["prompt_version"].endswith("reviser/2")
    # "api" is planned again with its group (api and use case); the other groups are kept.
    replanned = [s for s in revised["steps"] if s["layer"] in ("api", "usecase")]
    assert replanned and all(rule in s["description"] for s in replanned)
    assert [kept(s) for s in revised["steps"] if s["layer"] not in ("api", "usecase")] == [
        kept(s) for s in plan["steps"] if s["layer"] not in ("api", "usecase")
    ]

    compared = api.get(f"/api/v1/plans/{plan['id']}/compare/{revised['id']}").json()
    assert compared["from_version"] == 1 and compared["to_version"] == 2
    assert {c["after"]["layer"] for c in compared["changed"]} <= {"api", "usecase"}
    assert all(c["fields"] == ["description"] for c in compared["changed"])
    assert compared["constraints_added"] == [rule]

    reply = api.get(f"/api/v1/plans/{revised['id']}/messages").json()["items"][-1]
    assert reply["created_version"] == 2 and reply["content"] == rule
    assert reply["delta"] == {"added": 0, "removed": 0, "changed": len(compared["changed"])}
    listing = api.get(f"/api/v1/processes/{plan['process_id']}/plans").json()
    assert [(p["version"], p["parent_version"]) for p in listing["items"]] == [(2, 1), (1, None)]


def test_constraints_carry_over_to_later_revisions(api: TestClient, tmp_path: Path) -> None:
    plan = first_plan(api, tmp_path)
    second = say(api, plan["id"], "Tolak pengajuan bila anggaran habis")["result"]["plan_id"]

    third = say(api, second, "Catat siapa yang menolak")["result"]

    revised = api.get(f"/api/v1/plans/{third['plan_id']}").json()
    assert revised["version"] == 3 and revised["parent_version"] == 2
    assert revised["constraints"] == [
        "Tolak pengajuan bila anggaran habis",
        "Catat siapa yang menolak",
    ]


def test_a_changed_draft_cannot_be_revised(api: TestClient, tmp_path: Path) -> None:
    plan = first_plan(api, tmp_path)
    changed = with_budget_check(P2P.read_text()).replace('name="Check budget"', 'name="Verify"')
    api.put(
        f"/api/v1/processes/{plan['process_id']}/draft", json={"xml": changed}
    ).raise_for_status()

    state = say(api, plan["id"], "Tolak pengajuan bila anggaran habis")

    assert state["status"] == "failed" and "changed after version 1" in state["error"]
    reply = api.get(f"/api/v1/plans/{plan['id']}/messages").json()["items"][-1]
    assert reply["status"] == "failed" and "Make a new plan" in reply["content"]


def test_messages_are_validated_and_need_a_plan(api: TestClient, tmp_path: Path) -> None:
    plan = first_plan(api, tmp_path)

    blank = api.post(f"/api/v1/plans/{plan['id']}/messages", json={"content": "   "})
    long = api.post(f"/api/v1/plans/{plan['id']}/messages", json={"content": "x" * 2001})
    missing = api.post("/api/v1/plans/nope/messages", json={"content": "Hi?"})

    assert blank.status_code == 422 and long.status_code == 422
    assert missing.status_code == 404


def test_versions_of_different_processes_cannot_be_compared(
    api: TestClient, tmp_path: Path
) -> None:
    one = first_plan(api, tmp_path / "a")
    other = first_plan(api, tmp_path / "b")

    response = api.get(f"/api/v1/plans/{one['id']}/compare/{other['id']}")

    assert response.status_code == 409 and response.json()["error"]["code"] == "PLAN_MISMATCH"


async def test_deleting_a_process_deletes_its_thread(
    api: TestClient, tmp_path: Path, graph: Neo4jGraphStore
) -> None:
    plan = first_plan(api, tmp_path)
    say(api, plan["id"], "Kenapa ada migrasi baru?")

    api.delete(f"/api/v1/processes/{plan['process_id']}").raise_for_status()

    left = await graph.read("MATCH (m:PlanMessage) RETURN count(m) AS n")
    assert left.records[0]["n"] == 0
