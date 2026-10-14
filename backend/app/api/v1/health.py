from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_graph
from app.graphstore.driver import GraphStore

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    neo4j: Literal["up", "down"]


@router.get("/health", summary="Backend and Neo4j status")
async def health(graph: Annotated[GraphStore, Depends(get_graph)]) -> Health:
    # Always 200: the frontend reads the body to explain what is down.
    if await graph.ping():
        return Health(status="ok", neo4j="up")
    return Health(status="degraded", neo4j="down")
