from app.main import create_app
from tests.fakes import FakeGraphStore, local_client, make_settings


def test_health_reports_neo4j_up() -> None:
    app = create_app(settings=make_settings(), graph=FakeGraphStore(status="up"))

    with local_client(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j": "up"}


def test_health_is_200_when_neo4j_is_down_so_the_ui_can_explain() -> None:
    app = create_app(settings=make_settings(), graph=FakeGraphStore(status="down"))

    with local_client(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "degraded", "neo4j": "down"}


def test_health_tells_wrong_credentials_apart_from_down() -> None:
    app = create_app(settings=make_settings(), graph=FakeGraphStore(status="auth_failed"))

    with local_client(app) as client:
        response = client.get("/api/v1/health")

    assert response.json() == {"status": "degraded", "neo4j": "auth_failed"}
