from fastapi.testclient import TestClient

from app.main import create_app
from tests.fakes import FakeGraphStore, make_settings


def test_health_reports_neo4j_up() -> None:
    app = create_app(settings=make_settings(), graph=FakeGraphStore(reachable=True))

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j": "up"}


def test_health_is_200_when_neo4j_is_down_so_the_ui_can_explain() -> None:
    app = create_app(settings=make_settings(), graph=FakeGraphStore(reachable=False))

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "degraded", "neo4j": "down"}
