from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.graphstore.driver import Neo4jGraphStore
from app.main import create_app
from tests.fakes import local_client, make_settings


@pytest.fixture
def test_settings() -> Settings:
    return make_settings()


async def _wipe(store: Neo4jGraphStore) -> None:
    if await store.status() != "up":
        pytest.fail(
            "neo4j-test is not reachable on 127.0.0.1:7688. "
            "Start it with `docker compose --profile test up -d neo4j-test`, "
            'or skip these tests with -m "not integration".'
        )
    await store.write("MATCH (n) DETACH DELETE n")


@pytest.fixture
async def graph(test_settings: Settings) -> AsyncIterator[Neo4jGraphStore]:
    store = Neo4jGraphStore.from_settings(test_settings)
    await _wipe(store)
    try:
        yield store
    finally:
        await store.close()


@pytest.fixture
def api(graph: Neo4jGraphStore, test_settings: Settings) -> Iterator[TestClient]:
    # `graph` runs first so the database is already empty; the app opens its own driver
    # inside the TestClient's event loop.
    app = create_app(settings=test_settings)
    with local_client(app) as client:
        yield client
