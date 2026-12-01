"""Project plans in Neo4j: `(:Project)-[:HAS_PROJECT_PLAN]->(:ProjectPlan)`, stored as JSON like
process plans, and the plan history of every process in a project."""

from typing import Any

from app.core.errors import Conflict
from app.graphstore.driver import GraphStore
from app.plans.models import PlanHistoryItem, ProjectPlan, ProjectPlanListItem


class Neo4jProjectPlanRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def add(self, plan: ProjectPlan) -> None:
        count = {o: sum(i.outcome == o for i in plan.items) for o in ("planned", "reused")}
        result = await self._graph.write(
            """
            MATCH (p:Project {id: $project_id})
            CREATE (p)-[:HAS_PROJECT_PLAN]->(:ProjectPlan {
                id: $id, project_id: $project_id, version: $version, created_at: $created_at,
                planned: $planned, reused: $reused, skipped: $skipped, json: $json
            })
            RETURN p.id AS id
            """,
            id=plan.id,
            project_id=plan.project_id,
            version=plan.version,
            created_at=plan.created_at,
            planned=count["planned"],
            reused=count["reused"],
            skipped=len(plan.items) - count["planned"] - count["reused"],
            json=plan.model_dump_json(),
        )
        if not result.records:
            raise Conflict(
                "The project was deleted while it was being planned.", code="PROJECT_NOT_FOUND"
            )

    async def next_version(self, project_id: str) -> int:
        result = await self._graph.read(
            "MATCH (:Project {id: $id})-[:HAS_PROJECT_PLAN]->(p:ProjectPlan) "
            "RETURN max(p.version) AS v",
            id=project_id,
        )
        latest = result.records[0]["v"] if result.records else None
        return int(latest or 0) + 1

    async def list_for_project(self, project_id: str) -> list[ProjectPlanListItem]:
        result = await self._graph.read(
            """
            MATCH (:Project {id: $id})-[:HAS_PROJECT_PLAN]->(p:ProjectPlan)
            RETURN p {.id, .version, .created_at, .planned, .reused, .skipped} AS p
            ORDER BY p.version DESC
            """,
            id=project_id,
        )
        return [ProjectPlanListItem.model_validate(_native(r["p"])) for r in result.records]

    async def get(self, plan_id: str) -> ProjectPlan | None:
        result = await self._graph.read(
            "MATCH (p:ProjectPlan {id: $id}) RETURN p.json AS json", id=plan_id
        )
        return (
            ProjectPlan.model_validate_json(result.records[0]["json"]) if result.records else None
        )

    async def history(self, project_id: str) -> list[PlanHistoryItem]:
        result = await self._graph.read(
            """
            MATCH (:Project {id: $id})-[:HAS_PROCESS]->(process:Process)-[:HAS_PLAN]->(p:Plan)
            RETURN p {
                .id, .version, .parent_version, .status, .created_at, .steps, .changes, .missing,
                process_id: process.id, process_name: process.name, level: process.level
            } AS p
            ORDER BY p.created_at DESC
            """,
            id=project_id,
        )
        return [PlanHistoryItem.model_validate(_native(r["p"])) for r in result.records]


def _native(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "created_at": row["created_at"].to_native()}
