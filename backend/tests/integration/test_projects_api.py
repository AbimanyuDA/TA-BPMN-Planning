from pathlib import Path

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def create(api: TestClient, root: Path, name: str = "Simple ERP") -> dict[str, object]:
    response = api.post("/api/v1/projects", json={"name": name, "root_path": str(root)})
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def test_create_then_list_and_get(api: TestClient, tmp_path: Path) -> None:
    project = create(api, tmp_path)

    listed = api.get("/api/v1/projects").json()["items"]
    fetched = api.get(f"/api/v1/projects/{project['id']}").json()

    assert [item["id"] for item in listed] == [project["id"]]
    assert fetched == project
    assert fetched["root_path"] == str(tmp_path.resolve())


def test_list_is_newest_first(api: TestClient, tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    older = create(api, tmp_path / "a", "Older")
    newer = create(api, tmp_path / "b", "Newer")

    ids = [item["id"] for item in api.get("/api/v1/projects").json()["items"]]

    assert ids == [newer["id"], older["id"]]


def test_same_folder_twice_returns_409_with_existing_id(api: TestClient, tmp_path: Path) -> None:
    project = create(api, tmp_path)

    response = api.post("/api/v1/projects", json={"name": "Copy", "root_path": str(tmp_path)})

    assert response.status_code == 409
    assert response.json()["error"]["details"] == {"project_id": project["id"]}


def test_missing_folder_returns_422_with_code(api: TestClient, tmp_path: Path) -> None:
    response = api.post(
        "/api/v1/projects", json={"name": "Ghost", "root_path": str(tmp_path / "missing")}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FOLDER_NOT_FOUND"


def test_blank_name_returns_field_error(api: TestClient, tmp_path: Path) -> None:
    response = api.post("/api/v1/projects", json={"name": "  ", "root_path": str(tmp_path)})

    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"][0]["field"] == "body.name"


def test_patch_renames_and_sets_layer_rules(api: TestClient, tmp_path: Path) -> None:
    project = create(api, tmp_path)
    rules = [{"glob": "backend/internal/*/usecase/**", "layer": "usecase"}]

    response = api.patch(
        f"/api/v1/projects/{project['id']}", json={"name": "Mini ERP", "layer_rules": rules}
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Mini ERP"
    assert response.json()["layer_rules"] == rules
    assert response.json()["updated_at"] >= project["updated_at"]  # type: ignore[operator]


def test_patch_cannot_change_root_path(api: TestClient, tmp_path: Path) -> None:
    project = create(api, tmp_path)

    response = api.patch(f"/api/v1/projects/{project['id']}", json={"root_path": "/tmp"})

    assert response.status_code == 422


def test_delete_then_get_is_404(api: TestClient, tmp_path: Path) -> None:
    project = create(api, tmp_path)

    deleted = api.delete(f"/api/v1/projects/{project['id']}")
    missing = api.get(f"/api/v1/projects/{project['id']}")

    assert deleted.status_code == 204
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "PROJECT_NOT_FOUND"
    assert tmp_path.is_dir()


def test_health_reports_neo4j_up(api: TestClient) -> None:
    assert api.get("/api/v1/health").json() == {"status": "ok", "neo4j": "up"}
