from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fakes import FakeGraphStore, local_client, make_settings

ALLOWED_ORIGIN = "http://127.0.0.1:5180"


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(settings=make_settings(cors_origins=ALLOWED_ORIGIN), graph=FakeGraphStore())
    with local_client(app) as client:
        yield client


@pytest.mark.parametrize("host", ["127.0.0.1:8100", "localhost:8100", "[::1]:8100", "localhost"])
def test_loopback_host_names_are_accepted(api: TestClient, host: str) -> None:
    response = api.get("/api/v1/health", headers={"host": host})

    assert response.status_code == 200


@pytest.mark.parametrize(
    "host", ["evil.example:8100", "192.168.1.5:8100", "127.0.0.1.evil.example"]
)
def test_foreign_host_is_rejected_to_stop_dns_rebinding(api: TestClient, host: str) -> None:
    response = api.get("/api/v1/health", headers={"host": host})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "HOST_NOT_ALLOWED"


def test_foreign_origin_cannot_change_data(api: TestClient) -> None:
    response = api.post(
        "/api/v1/projects",
        json={"name": "x", "root_path": "/tmp"},
        headers={"origin": "http://evil.example"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"


def test_foreign_origin_cannot_list_folders(api: TestClient, tmp_path: Path) -> None:
    response = api.get(
        "/api/v1/fs/directories",
        params={"path": str(tmp_path)},
        headers={"origin": "http://evil.example"},
    )

    assert response.status_code == 403


def test_allowed_origin_passes(api: TestClient, tmp_path: Path) -> None:
    response = api.get(
        "/api/v1/fs/directories", params={"path": str(tmp_path)}, headers={"origin": ALLOWED_ORIGIN}
    )

    assert response.status_code == 200
