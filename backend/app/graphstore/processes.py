from dataclasses import asdict
from typing import Any

from neo4j import Record

from app.bpmn.activity_graph import ActivityGraph
from app.graphstore.driver import GraphStore
from app.processes.models import Process, ProcessVersion, VersionKind

# A version's activity graph is stored as the paper defines it: (:Activity) nodes linked by
# [:REL {type, role}] edges, so later milestones can query it with Cypher.

_WITH_VERSIONS = """
    OPTIONAL MATCH (p)-[:HAS_VERSION]->(b:ProcessVersion {kind: 'baseline'})
    OPTIONAL MATCH (p)-[:HAS_VERSION]->(d:ProcessVersion {kind: 'draft'})
    RETURN p,
           b {.id, .kind, .xml_hash, .created_at, .updated_at} AS baseline,
           d {.id, .kind, .xml_hash, .created_at, .updated_at} AS draft
"""


class Neo4jProcessRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def add(self, process: Process, xml: str, activity_graph: ActivityGraph) -> None:
        await self._graph.write(
            """
            MATCH (project:Project {id: $project_id})
            CREATE (project)-[:HAS_PROCESS]->(:Process {
                id: $id, project_id: $project_id, bpmn_process_id: $bpmn_process_id,
                name: $name, source_path: $source_path, created_at: $created_at
            })
            """,
            id=process.id,
            project_id=process.project_id,
            bpmn_process_id=process.bpmn_process_id,
            name=process.name,
            source_path=process.source_path,
            created_at=process.created_at,
        )
        await self._write_version(process.id, process.baseline, xml, activity_graph)

    async def save_draft(
        self, process_id: str, version: ProcessVersion, xml: str, graph: ActivityGraph
    ) -> None:
        await self.delete_draft(process_id)
        await self._write_version(process_id, version, xml, graph)

    async def list_for_project(self, project_id: str) -> list[Process]:
        result = await self._graph.read(
            "MATCH (p:Process {project_id: $project_id})"
            + _WITH_VERSIONS
            + "ORDER BY p.created_at",
            project_id=project_id,
        )
        return [_to_process(r) for r in result.records]

    async def get(self, process_id: str) -> Process | None:
        result = await self._graph.read(
            "MATCH (p:Process {id: $id})" + _WITH_VERSIONS, id=process_id
        )
        return _to_process(result.records[0]) if result.records else None

    async def exists(self, project_id: str, bpmn_process_id: str) -> Process | None:
        processes = await self.list_for_project(project_id)
        return next((p for p in processes if p.bpmn_process_id == bpmn_process_id), None)

    async def xml(self, process_id: str, kind: VersionKind) -> str | None:
        result = await self._graph.read(
            "MATCH (:Process {id: $id})-[:HAS_VERSION]->(v:ProcessVersion {kind: $kind}) "
            "RETURN v.xml AS xml",
            id=process_id,
            kind=kind,
        )
        return result.records[0]["xml"] if result.records else None

    async def delete(self, process_id: str) -> bool:
        result = await self._graph.write(
            """
            MATCH (p:Process {id: $id})
            OPTIONAL MATCH (p)-[:HAS_VERSION]->(v)
            OPTIONAL MATCH (v)-[:HAS_ACTIVITY]->(a)
            DETACH DELETE a, v, p
            RETURN count(DISTINCT p) AS deleted
            """,
            id=process_id,
        )
        return bool(result.records and result.records[0]["deleted"])

    async def delete_draft(self, process_id: str) -> None:
        await self._delete_versions(process_id, "draft")

    async def _delete_versions(self, process_id: str, kind: VersionKind) -> None:
        await self._graph.write(
            """
            MATCH (:Process {id: $id})-[:HAS_VERSION]->(v:ProcessVersion {kind: $kind})
            OPTIONAL MATCH (v)-[:HAS_ACTIVITY]->(a)
            DETACH DELETE a, v
            """,
            id=process_id,
            kind=kind,
        )

    async def _write_version(
        self, process_id: str, version: ProcessVersion, xml: str, graph: ActivityGraph
    ) -> None:
        await self._graph.write(
            """
            MATCH (p:Process {id: $process_id})
            CREATE (p)-[:HAS_VERSION]->(v:ProcessVersion {
                id: $id, kind: $kind, xml: $xml, xml_hash: $xml_hash,
                created_at: $created_at, updated_at: $updated_at
            })
            WITH v
            UNWIND $activities AS a
            CREATE (v)-[:HAS_ACTIVITY]->(:Activity {
                version_id: $id, key: a.key, name: a.name, kind: a.kind, type: a.type,
                bpmn_id: a.bpmn_id, lane: a.lane, invisible_kind: a.invisible_kind
            })
            """,
            process_id=process_id,
            id=version.id,
            kind=version.kind,
            xml=xml,
            xml_hash=version.xml_hash,
            created_at=version.created_at,
            updated_at=version.updated_at,
            activities=[_activity_props(a) for a in graph.activities],
        )
        await self._graph.write(
            """
            UNWIND $relations AS r
            MATCH (s:Activity {version_id: $id, key: r.source})
            MATCH (t:Activity {version_id: $id, key: r.target})
            CREATE (s)-[:REL {
                type: r.type, role: r.role, gateway: r.gateway, condition: r.condition,
                label: r.label, via: r.via
            }]->(t)
            """,
            id=version.id,
            relations=[asdict(r) for r in graph.relations],
        )


def _activity_props(activity: Any) -> dict[str, Any]:
    return {
        "key": activity.key,
        "name": activity.name,
        "kind": activity.kind,
        "type": activity.type,
        "bpmn_id": activity.bpmn_id,
        "lane": activity.lane,
        "invisible_kind": activity.invisible_kind,
    }


def _to_version(data: dict[str, Any] | None) -> ProcessVersion | None:
    if not data or data.get("id") is None:
        return None
    return ProcessVersion(
        id=data["id"],
        kind=data["kind"],
        xml_hash=data["xml_hash"],
        created_at=data["created_at"].to_native(),
        updated_at=data["updated_at"].to_native(),
    )


def _to_process(record: Record) -> Process:
    node = dict(record["p"])
    baseline = _to_version(record["baseline"])
    if baseline is None:
        raise RuntimeError(f"Process {node['id']} has no baseline version")
    return Process(
        id=node["id"],
        project_id=node["project_id"],
        bpmn_process_id=node["bpmn_process_id"],
        name=node["name"],
        source_path=node.get("source_path"),
        created_at=node["created_at"].to_native(),
        baseline=baseline,
        draft=_to_version(record["draft"]),
    )
