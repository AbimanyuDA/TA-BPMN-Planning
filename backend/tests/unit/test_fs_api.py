from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from tests.bpmn_builder import bpmn
from tests.fakes import FakeGraphStore, local_client, make_settings


def client(host: str) -> TestClient:
    app = create_app(settings=make_settings(), graph=FakeGraphStore())
    return local_client(app, peer=host)


def test_local_client_gets_folder_listing(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / ".git").mkdir()

    with client("127.0.0.1") as api:
        response = api.get("/api/v1/fs/directories", params={"path": str(tmp_path)})

    assert response.status_code == 200
    assert response.json()["entries"] == [
        {"name": "repo", "path": str(tmp_path / "repo"), "markers": [".git"]}
    ]


def test_ipv6_loopback_is_local(tmp_path: Path) -> None:
    with client("::1") as api:
        response = api.get("/api/v1/fs/directories", params={"path": str(tmp_path)})

    assert response.status_code == 200


def test_bpmn_files_are_found_in_a_folder_before_it_is_a_project(tmp_path: Path) -> None:
    level_two = tmp_path / "docs" / "bpmn" / "level-2"
    level_two.mkdir(parents=True)
    (level_two / "permintaan.bpmn").write_bytes(
        bpmn([("S", "startEvent", "Start")], [], process_id="REQ", name="Permintaan cuti")
    )
    (tmp_path / "docs" / "broken.bpmn").write_text("not xml")

    with client("127.0.0.1") as api:
        response = api.get("/api/v1/fs/bpmn-files", params={"path": str(tmp_path)})

    assert response.status_code == 200, response.text
    items = {item["path"]: item for item in response.json()["items"]}
    assert set(items) == {"docs/bpmn/level-2/permintaan.bpmn", "docs/broken.bpmn"}
    found = items["docs/bpmn/level-2/permintaan.bpmn"]
    assert found["processes"] == [{"id": "REQ", "name": "Permintaan cuti", "level": 2}]
    assert found["error"] is None
    assert items["docs/broken.bpmn"]["processes"] == []
    assert items["docs/broken.bpmn"]["error"]


def test_folder_without_bpmn_gives_an_empty_list(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("no diagrams here")

    with client("127.0.0.1") as api:
        response = api.get("/api/v1/fs/bpmn-files", params={"path": str(tmp_path)})

    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_bpmn_scan_refuses_the_home_folder() -> None:
    with client("127.0.0.1") as api:
        response = api.get("/api/v1/fs/bpmn-files", params={"path": str(Path.home())})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FOLDER_TOO_BROAD"


def test_bpmn_scan_of_a_missing_folder(tmp_path: Path) -> None:
    with client("127.0.0.1") as api:
        response = api.get("/api/v1/fs/bpmn-files", params={"path": str(tmp_path / "gone")})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FOLDER_NOT_FOUND"


def test_remote_client_cannot_scan_for_bpmn(tmp_path: Path) -> None:
    with client("192.168.1.20") as api:
        response = api.get("/api/v1/fs/bpmn-files", params={"path": str(tmp_path)})

    assert response.status_code == 403


def test_remote_client_is_refused(tmp_path: Path) -> None:
    with client("192.168.1.20") as api:
        response = api.get("/api/v1/fs/directories", params={"path": str(tmp_path)})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "LOCAL_ONLY"
