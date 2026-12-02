"""Plans in Neo4j: `(:Process)-[:HAS_PLAN]->(:Plan)`. The plan itself is stored as JSON; the
node keeps what lists and lookups need."""

from typing import Any

from neo4j import exceptions as neo4j_errors

from app.core.errors import Conflict
from app.graphstore.driver import GraphStore
from app.plans.models import Plan, PlanBpmn, PlanListItem


class Neo4jPlanRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def add(self, plan: Plan) -> None:
        try:
            result = await self._graph.write(
                """
                MATCH (p:Process {id: $process_id})
                CREATE (p)-[:HAS_PLAN]->(:Plan {
                    id: $id, process_id: $process_id, version: $version,
                    parent_version: $parent_version, status: $status,
                    created_at: $created_at, steps: $steps, changes: $changes,
                    missing: $missing, json: $json
                })
                RETURN p.id AS id
                """,
                **_row(plan),
            )
        except neo4j_errors.ConstraintError as exc:
            raise Conflict(
                "A plan with this id or version already exists.", code="PLAN_EXISTS"
            ) from exc
        if not result.records:
            raise Conflict(
                "The process was deleted while its plan was being made.", code="PROCESS_NOT_FOUND"
            )

    async def keep_bpmn(self, plan_id: str, before: str | None, after: str | None) -> None:
        """Kept beside the plan JSON, not in it, so reading a plan stays small."""
        await self._graph.write(
            """
            MATCH (p:Plan {id: $id})
            SET p.bpmn_before = coalesce($before, p.bpmn_before),
                p.bpmn_after = coalesce($after, p.bpmn_after)
            """,
            id=plan_id,
            before=before,
            after=after,
        )

    async def bpmn(self, plan_id: str) -> PlanBpmn | None:
        result = await self._graph.read(
            "MATCH (p:Plan {id: $id}) RETURN p.bpmn_before AS before, p.bpmn_after AS after",
            id=plan_id,
        )
        if not result.records:
            return None
        record = result.records[0]
        return PlanBpmn(before=record["before"], after=record["after"])

    async def next_version(self, process_id: str) -> int:
        result = await self._graph.read(
            "MATCH (:Process {id: $id})-[:HAS_PLAN]->(p:Plan) RETURN max(p.version) AS v",
            id=process_id,
        )
        latest = result.records[0]["v"] if result.records else None
        return int(latest or 0) + 1

    async def list_for_process(self, process_id: str) -> list[PlanListItem]:
        result = await self._graph.read(
            """
            MATCH (:Process {id: $id})-[:HAS_PLAN]->(p:Plan)
            RETURN p {
                .id, .version, .parent_version, .status, .created_at, .steps, .changes, .missing
            } AS p
            ORDER BY p.version DESC
            """,
            id=process_id,
        )
        return [
            PlanListItem.model_validate({**r["p"], "created_at": r["p"]["created_at"].to_native()})
            for r in result.records
        ]

    async def get(self, plan_id: str) -> Plan | None:
        result = await self._graph.read(
            "MATCH (p:Plan {id: $id}) RETURN p.json AS json", id=plan_id
        )
        return Plan.model_validate_json(result.records[0]["json"]) if result.records else None


def _row(plan: Plan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "process_id": plan.process_id,
        "version": plan.version,
        "parent_version": plan.parent_version,
        "status": plan.status,
        "created_at": plan.created_at,
        "steps": len(plan.steps),
        "changes": len(plan.changes),
        "missing": sum(c.status == "missing" for c in plan.checklist_coverage),
        "json": plan.model_dump_json(),
    }
