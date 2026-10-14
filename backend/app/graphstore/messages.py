"""The revision thread in Neo4j: `(:Process)-[:HAS_PLAN_MESSAGE]->(:PlanMessage)`, stored as JSON
like plans, so deleting a process deletes its thread."""

from app.graphstore.driver import GraphStore
from app.plans.models import PlanMessage


class Neo4jMessageRepository:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph

    async def add(self, message: PlanMessage) -> None:
        # Nothing is written when the process is gone: a reply that finishes after the process
        # was deleted has nowhere to go.
        await self._graph.write(
            """
            MATCH (p:Process {id: $process_id})
            CREATE (p)-[:HAS_PLAN_MESSAGE]->(:PlanMessage {
                id: $id, process_id: $process_id, plan_id: $plan_id,
                created_at: $created_at, json: $json
            })
            """,
            id=message.id,
            process_id=message.process_id,
            plan_id=message.plan_id,
            created_at=message.created_at,
            json=message.model_dump_json(),
        )

    async def list_for_process(self, process_id: str) -> list[PlanMessage]:
        result = await self._graph.read(
            """
            MATCH (:Process {id: $id})-[:HAS_PLAN_MESSAGE]->(m:PlanMessage)
            RETURN m.json AS json
            ORDER BY m.created_at, m.id
            """,
            id=process_id,
        )
        return [PlanMessage.model_validate_json(r["json"]) for r in result.records]

    async def delete(self, message_id: str) -> None:
        await self._graph.write("MATCH (m:PlanMessage {id: $id}) DETACH DELETE m", id=message_id)
