from typing import Any

import pytest
from neo4j import exceptions as neo4j_errors

from app.core.errors import ServiceUnavailable
from app.graphstore.driver import Neo4jGraphStore


class FailingDriver:
    def __init__(self, error: Exception) -> None:
        self.error = error

    async def execute_query(self, *args: Any, **kwargs: Any) -> Any:
        raise self.error

    async def verify_connectivity(self) -> None:
        raise self.error

    async def close(self) -> None:
        return None


def store_failing_with(error: Exception) -> Neo4jGraphStore:
    return Neo4jGraphStore(FailingDriver(error), "bolt://127.0.0.1:9999")  # type: ignore[arg-type]


async def test_wrong_credentials_point_to_env_file() -> None:
    store = store_failing_with(neo4j_errors.AuthError("unauthorized"))

    with pytest.raises(ServiceUnavailable) as caught:
        await store.read("RETURN 1")

    assert caught.value.code == "NEO4J_AUTH_FAILED"
    assert ".env" in caught.value.message


async def test_unreachable_database_says_how_to_start_it() -> None:
    store = store_failing_with(neo4j_errors.ServiceUnavailable("connection refused"))

    with pytest.raises(ServiceUnavailable) as caught:
        await store.write("RETURN 1")

    assert caught.value.code == "NEO4J_UNAVAILABLE"
    assert "docker compose up -d neo4j" in caught.value.message


async def test_status_is_down_instead_of_raising() -> None:
    store = store_failing_with(neo4j_errors.ServiceUnavailable("down"))

    assert await store.status() == "down"


async def test_status_reports_wrong_credentials() -> None:
    store = store_failing_with(neo4j_errors.AuthError("unauthorized"))

    assert await store.status() == "auth_failed"
