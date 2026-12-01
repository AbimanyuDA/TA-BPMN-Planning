from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel

from app.api.deps import get_graph
from app.api.v1.projects import get_project_service
from app.core.layers import Layer
from app.embedding.base import Embedder
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.indexing.browse import CodeBrowser, FileText, FileTree
from app.indexing.service import IndexService, IndexStatus
from app.jobs.runner import Job, JobRunner
from app.projects.service import ProjectService

router = APIRouter(tags=["code index"])
SNIPPET_LINES = 30


class SearchHitOut(BaseModel):
    chunk_id: str
    symbol_id: str
    path: str
    symbol: str
    kind: str
    layer: str
    start_line: int
    end_line: int
    snippet: str
    score: float
    fulltext_rank: int | None
    vector_rank: int | None


class SearchResponse(BaseModel):
    hits: list[SearchHitOut]
    warnings: list[str]


def get_index_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    projects: Annotated[ProjectService, Depends(get_project_service)],
) -> IndexService:
    state = request.app.state
    return IndexService(
        projects, graph, cast(JobRunner, state.jobs), cast(Embedder, state.code_embedder)
    )


Service = Annotated[IndexService, Depends(get_index_service)]


@router.post(
    "/projects/{project_id}/index",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Index the project folder in the background",
)
async def start_index(project_id: str, service: Service) -> Job:
    return await service.start(project_id)


@router.get("/projects/{project_id}/index", summary="Current index and the latest indexing job")
async def index_status(project_id: str, service: Service) -> IndexStatus:
    return await service.status(project_id)


@router.get("/projects/{project_id}/search", summary="Search the code: full-text and vector, fused")
async def search(
    project_id: str,
    service: Service,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    layer: Layer | None = None,
    k: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchResponse:
    result = await service.search(project_id, q, str(layer) if layer else None, k)
    hits = [
        SearchHitOut(
            chunk_id=h.chunk.chunk_id,
            symbol_id=h.chunk.symbol_id,
            path=h.chunk.path,
            symbol=h.chunk.symbol,
            kind=h.chunk.kind,
            layer=h.chunk.layer,
            start_line=h.chunk.start_line,
            end_line=h.chunk.end_line,
            snippet="\n".join(h.chunk.text.splitlines()[:SNIPPET_LINES]),
            score=h.score,
            fulltext_rank=h.fulltext_rank,
            vector_rank=h.vector_rank,
        )
        for h in result.hits
    ]
    return SearchResponse(hits=hits, warnings=list(result.warnings))


def get_code_browser(graph: Annotated[GraphStore, Depends(get_graph)]) -> CodeBrowser:
    return CodeBrowser(Neo4jCodeRepository(graph))


Browser = Annotated[CodeBrowser, Depends(get_code_browser)]
Projects = Annotated[ProjectService, Depends(get_project_service)]


@router.get("/projects/{project_id}/files", summary="Every file in the current code index")
async def indexed_files(project_id: str, browser: Browser, projects: Projects) -> FileTree:
    await projects.get(project_id)
    return await browser.tree(project_id)


@router.get(
    "/projects/{project_id}/files/content",
    summary="One indexed file's text, rebuilt from the index (secrets redacted)",
)
async def indexed_file_text(
    project_id: str,
    browser: Browser,
    projects: Projects,
    path: Annotated[str, Query(min_length=1, max_length=1024)],
) -> FileText:
    await projects.get(project_id)
    return await browser.text(project_id, path)
