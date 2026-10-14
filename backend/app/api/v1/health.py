from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_graph
from app.graphstore.driver import GraphStore, Neo4jStatus

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    neo4j: Neo4jStatus


@router.get("/health", summary="Backend and Neo4j status")
async def health(graph: Annotated[GraphStore, Depends(get_graph)]) -> Health:
    # Always 200: the frontend reads the body to explain what is down.
    neo4j = await graph.status()
    return Health(status="ok" if neo4j == "up" else "degraded", neo4j=neo4j)
