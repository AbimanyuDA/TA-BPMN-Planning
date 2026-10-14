from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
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


def test_remote_client_is_refused(tmp_path: Path) -> None:
    with client("192.168.1.20") as api:
        response = api.get("/api/v1/fs/directories", params={"path": str(tmp_path)})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "LOCAL_ONLY"
