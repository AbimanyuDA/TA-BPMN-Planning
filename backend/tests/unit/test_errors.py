from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.core.errors import Conflict, NotFound, install_error_handlers


class Payload(BaseModel):
    name: str = Field(min_length=1)


def make_client() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/missing")
    async def missing() -> None:
        raise NotFound("Project p1 does not exist.", details={"project_id": "p1"})

    @app.get("/conflict")
    async def conflict() -> None:
        raise Conflict("Already registered.", code="PROJECT_EXISTS")

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internals")

    @app.post("/payload")
    async def payload(body: Payload) -> Payload:
        return body

    return TestClient(app, raise_server_exceptions=False)


def test_app_error_uses_envelope_and_status() -> None:
    response = make_client().get("/missing")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "NOT_FOUND",
            "message": "Project p1 does not exist.",
            "details": {"project_id": "p1"},
        }
    }


def test_code_can_be_overridden_per_raise() -> None:
    response = make_client().get("/conflict")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROJECT_EXISTS"


def test_validation_error_lists_field_paths() -> None:
    response = make_client().post("/payload", json={"name": ""})

    body = response.json()["error"]
    assert response.status_code == 422
    assert body["code"] == "INVALID_INPUT"
    assert body["details"]["fields"][0]["field"] == "body.name"


def test_unknown_route_still_uses_envelope() -> None:
    response = make_client().get("/nope")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_unexpected_exception_hides_internals() -> None:
    response = make_client().get("/boom")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internals" not in response.text
