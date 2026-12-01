import logging
from dataclasses import asdict
from typing import Any

from neo4j import AsyncManagedTransaction, Record
from neo4j import exceptions as neo4j_errors

from app.bpmn.activity_graph import ActivityGraph
from app.core.errors import Conflict
from app.graphstore.driver import GraphStore
from app.processes.models import Process, ProcessVersion, VersionKind

logger = logging.getLogger(__name__)

# A version's activity graph is stored as the paper defines it: (:Activity) nodes linked by
# [:REL {type, role}] edges, so later milestones can query it with Cypher.

_WITH_VERSIONS = """
    OPTIONAL MATCH (p)-[:HAS_VERSION]->(b:ProcessVersion {kind: 'baseline'})
    OPTIONAL MATCH (p)-[:HAS_VERSION]->(d:ProcessVersion {kind: 'draft'})
    WITH p, b, d ORDER BY d.updated_at DESC
    WITH p, b, collect(d)[0] AS d
    RETURN p,
           b {.id, .kind, .xml_hash, .created_at, .updated_at} AS baseline,
           d {.id, .kind, .xml_hash, .created_at, .updated_at} AS draft
"""


def identity_of(project_id: str, source_path: str | None, bpmn_process_id: str) -> str:
    """One process per (project, file, BPMN process id). New bpmn-js diagrams all start as
    `Process_1`, so the id alone is not unique within a project."""
    return f"{project_id}|{source_path or ''}|{bpmn_process_id}"


class Neo4jProcessRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def add(self, process: Process, xml: str, activity_graph: ActivityGraph) -> None:
        async def work(tx: AsyncManagedTransaction) -> None:
            await tx.run(
                """
                MATCH (project:Project {id: $project_id})
                CREATE (project)-[:HAS_PROCESS]->(:Process {
                    id: $id, project_id: $project_id, bpmn_process_id: $bpmn_process_id,
                    identity: $identity, name: $name, source_path: $source_path,
                    created_at: $created_at, level: $level
                })
                """,
                id=process.id,
                project_id=process.project_id,
                bpmn_process_id=process.bpmn_process_id,
                identity=identity_of(
                    process.project_id, process.source_path, process.bpmn_process_id
                ),
                name=process.name,
                source_path=process.source_path,
                created_at=process.created_at,
                level=process.level,
            )
            await _write_version(tx, process.id, process.baseline, xml, activity_graph)

        try:
            await self._graph.write_transaction(work)
        except neo4j_errors.ConstraintError as exc:
            raise Conflict(
                "This process was registered by another request a moment ago. Reload the list.",
                code="PROCESS_EXISTS",
            ) from exc

    async def save_draft(
        self, process_id: str, version: ProcessVersion, xml: str, graph: ActivityGraph
    ) -> None:
        async def work(tx: AsyncManagedTransaction) -> None:
            # Writing to the process node first takes its lock, so concurrent saves run one
            # after the other and exactly one draft remains.
            await tx.run(
                "MATCH (p:Process {id: $id}) SET p.draft_saved_at = $at",
                id=process_id,
                at=version.updated_at,
            )
            await _delete_versions(tx, process_id, "draft")
            await _write_version(tx, process_id, version, xml, graph)

        await self._graph.write_transaction(work)

    async def set_level(self, process_id: str, level: int | None) -> None:
        await self._graph.write(
            "MATCH (p:Process {id: $id}) SET p.level = $level", id=process_id, level=level
        )

    async def delete_draft(self, process_id: str) -> None:
        async def work(tx: AsyncManagedTransaction) -> None:
            await _delete_versions(tx, process_id, "draft")

        await self._graph.write_transaction(work)

    async def list_for_project(self, project_id: str) -> list[Process]:
        result = await self._graph.read(
            "MATCH (p:Process {project_id: $project_id})"
            + _WITH_VERSIONS
            + "ORDER BY p.created_at",
            project_id=project_id,
        )
        return [p for p in (_to_process(r) for r in result.records) if p is not None]

    async def get(self, process_id: str) -> Process | None:
        result = await self._graph.read(
            "MATCH (p:Process {id: $id})" + _WITH_VERSIONS, id=process_id
        )
        return _to_process(result.records[0]) if result.records else None

    async def find(
        self, project_id: str, source_path: str | None, bpmn_process_id: str
    ) -> Process | None:
        result = await self._graph.read(
            "MATCH (p:Process {identity: $identity})" + _WITH_VERSIONS,
            identity=identity_of(project_id, source_path, bpmn_process_id),
        )
        return _to_process(result.records[0]) if result.records else None

    async def xml(self, process_id: str, kind: VersionKind) -> str | None:
        result = await self._graph.read(
            "MATCH (:Process {id: $id})-[:HAS_VERSION]->(v:ProcessVersion {kind: $kind}) "
            "RETURN v.xml AS xml ORDER BY v.updated_at DESC LIMIT 1",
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
            OPTIONAL MATCH (p)-[:HAS_TRACE_LINK|HAS_EXEMPTION|HAS_PLAN|HAS_PLAN_MESSAGE]->(m)
            DETACH DELETE a, v, m, p
            RETURN count(DISTINCT p) AS deleted
            """,
            id=process_id,
        )
        return bool(result.records and result.records[0]["deleted"])


async def _delete_versions(tx: AsyncManagedTransaction, process_id: str, kind: VersionKind) -> None:
    await tx.run(
        """
        MATCH (:Process {id: $id})-[:HAS_VERSION]->(v:ProcessVersion {kind: $kind})
        OPTIONAL MATCH (v)-[:HAS_ACTIVITY]->(a)
        DETACH DELETE a, v
        """,
        id=process_id,
        kind=kind,
    )


async def _write_version(
    tx: AsyncManagedTransaction,
    process_id: str,
    version: ProcessVersion,
    xml: str,
    graph: ActivityGraph,
) -> None:
    await tx.run(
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
            bpmn_id: a.bpmn_id, lane: a.lane, invisible_kind: a.invisible_kind,
            stack: a.stack, stack_side: a.stack_side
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
    await tx.run(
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
        # Which stacked branching a non-prime task stands for, kept for querying the stored graph.
        "stack": activity.stack.kind if activity.stack else None,
        "stack_side": activity.stack.side if activity.stack else None,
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


def _to_process(record: Record) -> Process | None:
    node = dict(record["p"])
    baseline = _to_version(record["baseline"])
    if baseline is None:
        # Cannot happen with transactional writes; logged and skipped rather than failing the
        # whole project's list if a database was edited by hand.
        logger.warning("Process %s has no baseline version; it is left out", node.get("id"))
        return None
    return Process(
        id=node["id"],
        project_id=node["project_id"],
        bpmn_process_id=node["bpmn_process_id"],
        name=node["name"],
        source_path=node.get("source_path"),
        created_at=node["created_at"].to_native(),
        baseline=baseline,
        draft=_to_version(record["draft"]),
        level=node.get("level"),
    )
