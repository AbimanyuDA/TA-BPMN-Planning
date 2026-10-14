"""Trace links and layer exemptions in Neo4j, hanging off their process:

    (:Process)-[:HAS_TRACE_LINK]->(:TraceLink)
    (:Process)-[:HAS_EXEMPTION]->(:LayerExemption)

They are not tied to a code snapshot, so re-indexing leaves the mapping alone.
"""

from typing import Any

from neo4j import AsyncManagedTransaction
from neo4j import exceptions as neo4j_errors

from app.core.errors import Conflict
from app.graphstore.driver import GraphStore
from app.mapping.changes import MappingChanges
from app.mapping.models import Exemption, Target, TraceLink


class Neo4jMappingRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def links(self, process_id: str) -> list[TraceLink]:
        result = await self._graph.read(
            "MATCH (:Process {id: $id})-[:HAS_TRACE_LINK]->(l:TraceLink) RETURN l",
            id=process_id,
        )
        return [_link(record["l"]) for record in result.records]

    async def exemptions(self, process_id: str) -> list[Exemption]:
        result = await self._graph.read(
            "MATCH (:Process {id: $id})-[:HAS_EXEMPTION]->(e:LayerExemption) RETURN e",
            id=process_id,
        )
        return [_exemption(record["e"]) for record in result.records]

    async def apply(self, process_id: str, changes: MappingChanges) -> None:
        async def work(tx: AsyncManagedTransaction) -> None:
            await tx.run(
                "MATCH (l:TraceLink {process_id: $process_id}) WHERE l.id IN $ids DETACH DELETE l",
                process_id=process_id,
                ids=list(changes.delete_links),
            )
            await tx.run(
                "MATCH (e:LayerExemption {process_id: $process_id}) WHERE e.identity IN $ids "
                "DETACH DELETE e",
                process_id=process_id,
                ids=list(changes.delete_exemptions),
            )
            await tx.run(
                """
                MATCH (p:Process {id: $process_id})
                UNWIND $rows AS r
                MERGE (l:TraceLink {id: r.id})
                SET l += r
                MERGE (p)-[:HAS_TRACE_LINK]->(l)
                """,
                process_id=process_id,
                rows=[_link_row(link) for link in changes.upsert_links],
            )
            await tx.run(
                """
                MATCH (p:Process {id: $process_id})
                UNWIND $rows AS r
                MERGE (e:LayerExemption {identity: r.identity})
                SET e += r
                MERGE (p)-[:HAS_EXEMPTION]->(e)
                """,
                process_id=process_id,
                rows=[_exemption_row(e) for e in changes.upsert_exemptions],
            )

        try:
            await self._graph.write_transaction(work)
        except neo4j_errors.ConstraintError as exc:
            raise Conflict(
                "The mapping was changed by another request at the same moment. Reload it.",
                code="MAPPING_CONFLICT",
            ) from exc


def _link_row(link: TraceLink) -> dict[str, Any]:
    return {
        "id": link.id,
        "identity": link.identity,
        "process_id": link.process_id,
        "activity_id": link.activity_id,
        "layer": str(link.layer),
        "target_kind": link.target.kind,
        "target_ref": link.target.ref,
        "status": link.status,
        "source": link.source,
        "confidence": link.confidence,
        "reason": link.reason,
        "created_at": link.created_at,
        "updated_at": link.updated_at,
    }


def _exemption_row(exemption: Exemption) -> dict[str, Any]:
    return {
        "identity": exemption.identity,
        "process_id": exemption.process_id,
        "activity_id": exemption.activity_id,
        "layer": str(exemption.layer),
        "status": exemption.status,
        "source": exemption.source,
        "reason": exemption.reason,
        "created_at": exemption.created_at,
        "updated_at": exemption.updated_at,
    }


def _link(node: Any) -> TraceLink:
    data = dict(node)
    return TraceLink(
        id=data["id"],
        process_id=data["process_id"],
        activity_id=data["activity_id"],
        layer=data["layer"],
        target=Target(kind=data["target_kind"], ref=data["target_ref"]),
        status=data["status"],
        source=data["source"],
        confidence=data.get("confidence"),
        reason=data.get("reason") or "",
        created_at=data["created_at"].to_native(),
        updated_at=data["updated_at"].to_native(),
    )


def _exemption(node: Any) -> Exemption:
    data = dict(node)
    return Exemption(
        process_id=data["process_id"],
        activity_id=data["activity_id"],
        layer=data["layer"],
        status=data["status"],
        source=data["source"],
        reason=data.get("reason") or "",
        created_at=data["created_at"].to_native(),
        updated_at=data["updated_at"].to_native(),
    )
