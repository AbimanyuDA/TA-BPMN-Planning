from typing import Any, LiteralString

from fastapi import FastAPI
from fastapi.testclient import TestClient
from neo4j import EagerResult
from pydantic import SecretStr

from app.core.config import Settings
from app.graphstore.driver import Neo4jStatus


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "neo4j_uri": "bolt://127.0.0.1:7688",
        "neo4j_user": "neo4j",
        "neo4j_password": SecretStr("test-password"),
        "cors_origins": "http://127.0.0.1:5180",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


class FakeGraphStore:
    """Stands in for Neo4j in unit tests that only need status/close."""

    def __init__(self, *, status: Neo4jStatus = "up") -> None:
        self._status = status
        self.closed = False

    async def status(self) -> Neo4jStatus:
        return self._status

    async def read(self, query: LiteralString, **params: Any) -> EagerResult:
        raise AssertionError("unit tests must not query the graph")

    async def write(self, query: LiteralString, **params: Any) -> EagerResult:
        raise AssertionError("unit tests must not query the graph")

    async def write_transaction(self, work: Any) -> Any:
        raise AssertionError("unit tests must not query the graph")

    async def close(self) -> None:
        self.closed = True


def local_client(app: FastAPI, peer: str = "127.0.0.1") -> TestClient:
    """A TestClient that looks like the browser on this machine: loopback Host and peer."""
    return TestClient(app, base_url="http://127.0.0.1:8100", client=(peer, 50000))
