from typing import Any, LiteralString

from neo4j import EagerResult
from pydantic import SecretStr

from app.core.config import Settings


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
    """Stands in for Neo4j in unit tests that only need ping/close."""

    def __init__(self, *, reachable: bool = True) -> None:
        self.reachable = reachable
        self.closed = False

    async def ping(self) -> bool:
        return self.reachable

    async def read(self, query: LiteralString, **params: Any) -> EagerResult:
        raise AssertionError("unit tests must not query the graph")

    async def write(self, query: LiteralString, **params: Any) -> EagerResult:
        raise AssertionError("unit tests must not query the graph")

    async def close(self) -> None:
        self.closed = True
