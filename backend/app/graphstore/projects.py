import json
from datetime import datetime
from typing import Any

from neo4j import Record
from neo4j import exceptions as neo4j_errors

from app.core.errors import Conflict
from app.graphstore.driver import GraphStore
from app.projects.models import LayerRule, Project

# Neo4j properties cannot hold lists of maps, so layer rules are stored as a JSON string.


class Neo4jProjectRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def add(self, project: Project) -> None:
        try:
            await self._graph.write(
                """
                CREATE (:Project {
                    id: $id, name: $name, root_path: $root_path, layer_rules: $layer_rules,
                    created_at: $created_at, updated_at: $updated_at
                })
                """,
                id=project.id,
                name=project.name,
                root_path=project.root_path,
                layer_rules=_dump_rules(project.layer_rules),
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
        except neo4j_errors.ConstraintError as exc:
            # Lost a race with a concurrent create for the same folder.
            raise Conflict(
                "This folder was registered by another request a moment ago. Reload the list.",
                code="PROJECT_EXISTS",
            ) from exc

    async def list_all(self) -> list[Project]:
        result = await self._graph.read(
            "MATCH (p:Project) RETURN p ORDER BY p.created_at DESC, p.name"
        )
        return [_to_project(record) for record in result.records]

    async def get(self, project_id: str) -> Project | None:
        result = await self._graph.read("MATCH (p:Project {id: $id}) RETURN p", id=project_id)
        return _first(result.records)

    async def find_by_root(self, root_path: str) -> Project | None:
        result = await self._graph.read(
            "MATCH (p:Project {root_path: $root_path}) RETURN p", root_path=root_path
        )
        return _first(result.records)

    async def update(
        self,
        project_id: str,
        *,
        name: str | None,
        layer_rules: list[LayerRule] | None,
        updated_at: datetime,
    ) -> Project | None:
        result = await self._graph.write(
            """
            MATCH (p:Project {id: $id})
            SET p.name = coalesce($name, p.name),
                p.layer_rules = coalesce($layer_rules, p.layer_rules),
                p.updated_at = $updated_at
            RETURN p
            """,
            id=project_id,
            name=name,
            layer_rules=None if layer_rules is None else _dump_rules(layer_rules),
            updated_at=updated_at,
        )
        return _first(result.records)

    async def delete(self, project_id: str) -> bool:
        # Everything the tool stored for the project goes with it; the folder stays untouched.
        result = await self._graph.write(
            """
            MATCH (p:Project {id: $id})
            OPTIONAL MATCH (p)-[:HAS_PROCESS]->(process)
            OPTIONAL MATCH (process)-[:HAS_VERSION]->(version)
            OPTIONAL MATCH (version)-[:HAS_ACTIVITY]->(activity)
            OPTIONAL MATCH
                (process)-[:HAS_TRACE_LINK|HAS_EXEMPTION|HAS_PLAN|HAS_PLAN_MESSAGE]->(mapping)
            OPTIONAL MATCH (p)-[:HAS_PROJECT_PLAN]->(whole)
            DETACH DELETE activity, version, mapping, process, whole, p
            RETURN count(DISTINCT p) AS deleted
            """,
            id=project_id,
        )
        return bool(result.records and result.records[0]["deleted"])


def _dump_rules(rules: list[LayerRule]) -> str:
    return json.dumps([rule.model_dump(mode="json") for rule in rules])


def _first(records: list[Record]) -> Project | None:
    return _to_project(records[0]) if records else None


def _to_project(record: Record) -> Project:
    node: dict[str, Any] = dict(record["p"])
    return Project(
        id=node["id"],
        name=node["name"],
        root_path=node["root_path"],
        layer_rules=[LayerRule(**rule) for rule in json.loads(node["layer_rules"])],
        created_at=node["created_at"].to_native(),
        updated_at=node["updated_at"].to_native(),
    )
