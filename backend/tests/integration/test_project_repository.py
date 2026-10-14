from datetime import UTC, datetime

import pytest

from app.core.errors import Conflict
from app.graphstore.driver import Neo4jGraphStore
from app.graphstore.projects import Neo4jProjectRepository
from app.projects.models import LayerRule, Project

pytestmark = pytest.mark.integration

NOW = datetime(2026, 10, 14, 9, 0, tzinfo=UTC)


def project(project_id: str, root: str = "/srv/erp") -> Project:
    return Project(
        id=project_id,
        name="ERP",
        root_path=root,
        layer_rules=[LayerRule(glob="web/**", layer="ui")],
        created_at=NOW,
        updated_at=NOW,
    )


async def test_round_trip_keeps_layer_rules_and_times(graph: Neo4jGraphStore) -> None:
    repo = Neo4jProjectRepository(graph)

    await repo.add(project("p1"))

    assert await repo.get("p1") == project("p1")


async def test_concurrent_create_for_same_folder_hits_the_constraint(
    graph: Neo4jGraphStore,
) -> None:
    repo = Neo4jProjectRepository(graph)
    await repo.add(project("p1"))

    with pytest.raises(Conflict) as caught:
        await repo.add(project("p2"))

    assert caught.value.code == "PROJECT_EXISTS"


async def test_update_and_delete_of_missing_project_report_nothing(graph: Neo4jGraphStore) -> None:
    repo = Neo4jProjectRepository(graph)

    assert await repo.update("nope", name="x", layer_rules=None, updated_at=NOW) is None
    assert await repo.delete("nope") is False
