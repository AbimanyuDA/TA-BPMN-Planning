import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, Literal, LiteralString, Protocol, TypeVar

from neo4j import (
    AsyncDriver,
    AsyncGraphDatabase,
    AsyncManagedTransaction,
    EagerResult,
    NotificationMinimumSeverity,
    RoutingControl,
)
from neo4j import exceptions as neo4j_errors

from app.core.config import Settings
from app.core.errors import ServiceUnavailable
from app.graphstore.schema import SCHEMA_STATEMENTS

logger = logging.getLogger(__name__)


Neo4jStatus = Literal["up", "down", "auth_failed"]
T = TypeVar("T")
Work = Callable[[AsyncManagedTransaction], Awaitable[T]]


class GraphStore(Protocol):
    async def status(self) -> Neo4jStatus: ...

    async def read(self, query: LiteralString, **params: Any) -> EagerResult: ...

    async def write(self, query: LiteralString, **params: Any) -> EagerResult: ...

    async def write_transaction(self, work: Work[T]) -> T: ...

    async def close(self) -> None: ...


class Neo4jGraphStore:
    """Thin wrapper over the async driver.

    Schema constraints are applied lazily on the first successful query, so the API can start
    while Neo4j is still booting and recover once it comes up.
    """

    def __init__(self, driver: AsyncDriver, uri: str) -> None:
        self._driver = driver
        self._uri = uri
        self._schema_ready = False

    @classmethod
    def from_settings(cls, settings: Settings) -> "Neo4jGraphStore":
        driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
            notifications_min_severity=NotificationMinimumSeverity.WARNING,
        )
        return cls(driver, settings.neo4j_uri)

    async def status(self) -> Neo4jStatus:
        try:
            await self._driver.verify_connectivity()
        except neo4j_errors.AuthError:
            return "auth_failed"
        except (neo4j_errors.Neo4jError, neo4j_errors.DriverError, OSError):
            return "down"
        return "up"

    async def read(self, query: LiteralString, **params: Any) -> EagerResult:
        return await self._execute(query, params, RoutingControl.READ)

    async def write(self, query: LiteralString, **params: Any) -> EagerResult:
        return await self._execute(query, params, RoutingControl.WRITE)

    async def write_transaction(self, work: Work[T]) -> T:
        """Runs several queries as one transaction: all of them happen, or none do."""
        async with self._mapped_errors(), self._driver.session() as session:
            return await session.execute_write(work)

    async def close(self) -> None:
        await self._driver.close()

    async def _execute(
        self, query: LiteralString, params: dict[str, Any], routing: RoutingControl
    ) -> EagerResult:
        async with self._mapped_errors():
            result: EagerResult = await self._driver.execute_query(query, params, routing_=routing)
            return result

    @asynccontextmanager
    async def _mapped_errors(self) -> AsyncIterator[None]:
        try:
            if not self._schema_ready:
                await self._apply_schema()
            yield
        except neo4j_errors.AuthError as exc:
            raise ServiceUnavailable(
                "Neo4j rejected the credentials. Check NEO4J_USER and NEO4J_PASSWORD in .env.",
                code="NEO4J_AUTH_FAILED",
            ) from exc
        except (neo4j_errors.ServiceUnavailable, neo4j_errors.SessionExpired, OSError) as exc:
            raise ServiceUnavailable(
                f"Neo4j is not reachable at {self._uri}. "
                "Start it with `docker compose up -d neo4j` and try again.",
                code="NEO4J_UNAVAILABLE",
            ) from exc

    async def _apply_schema(self) -> None:
        for statement in SCHEMA_STATEMENTS:
            await self._driver.execute_query(statement)
        self._schema_ready = True
        logger.info("Neo4j schema constraints applied")
