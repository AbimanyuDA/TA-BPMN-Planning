from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel

from app.agents.mapper.retrieval import Neo4jCandidateSource
from app.agents.mapper.service import MapperService
from app.api.deps import get_graph
from app.api.v1.processes import get_process_service
from app.api.v1.projects import get_project_service
from app.core.keyed_locks import KeyedLocks
from app.core.layers import Layer
from app.embedding.base import Embedder
from app.graphstore.driver import GraphStore
from app.graphstore.mapping import Neo4jMappingRepository
from app.graphstore.targets import Neo4jCodeLookup
from app.jobs.runner import Job, JobRunner
from app.llm.registry import LLMRegistry
from app.mapping.models import (
    Exemption,
    ExemptionCreate,
    LinkCreate,
    LinkUpdate,
    LinkView,
    MappingView,
    SuggestRequest,
    TargetOption,
)
from app.mapping.service import MappingService
from app.mapping.transfer import ImportResult, MappingFile
from app.processes.service import ProcessService
from app.projects.service import ProjectService

router = APIRouter(tags=["mapping"])


class MappingOut(MappingView):
    job: Job | None
    model: str | None  # the model that checks suggestions, or None when none is configured


class TargetList(BaseModel):
    items: list[TargetOption]


def get_mapping_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    processes: Annotated[ProcessService, Depends(get_process_service)],
) -> MappingService:
    locks = cast(KeyedLocks, request.app.state.mapping_locks)
    return MappingService(processes, Neo4jMappingRepository(graph), Neo4jCodeLookup(graph), locks)


def get_mapper_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    processes: Annotated[ProcessService, Depends(get_process_service)],
    mapping: Annotated[MappingService, Depends(get_mapping_service)],
) -> MapperService:
    state = request.app.state
    llms = cast(LLMRegistry, state.llms)
    source = Neo4jCandidateSource(graph, cast(Embedder, state.code_embedder))
    return MapperService(
        processes,
        mapping,
        Neo4jCodeLookup(graph),
        source,
        llms.available("fast"),
        cast(JobRunner, state.jobs),
    )


Mapping = Annotated[MappingService, Depends(get_mapping_service)]
Mapper = Annotated[MapperService, Depends(get_mapper_service)]
Processes = Annotated[ProcessService, Depends(get_process_service)]


@router.get(
    "/processes/{process_id}/mapping",
    summary="Each task's links per layer, checked against the current code index",
)
async def get_mapping(
    process_id: str, mapping: Mapping, mapper: Mapper, processes: Processes, request: Request
) -> MappingOut:
    process = await processes.get(process_id)
    view = await mapping.view(process_id)
    llm = cast(LLMRegistry, request.app.state.llms).available("fast")
    return MappingOut(
        **view.model_dump(),
        job=mapper.latest(process.project_id, process_id),
        model=llm.model_id if llm else None,
    )


@router.post(
    "/processes/{process_id}/mapping/links",
    status_code=status.HTTP_201_CREATED,
    summary="Link a task to code by hand (stored as confirmed)",
)
async def add_link(process_id: str, data: LinkCreate, mapping: Mapping) -> LinkView:
    return await mapping.add_link(process_id, data)


@router.patch(
    "/processes/{process_id}/mapping/links/{link_id}",
    summary="Confirm, reject or re-target a link",
)
async def update_link(
    process_id: str, link_id: str, data: LinkUpdate, mapping: Mapping
) -> LinkView:
    return await mapping.update_link(process_id, link_id, data)


@router.delete(
    "/processes/{process_id}/mapping/links/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a link",
)
async def delete_link(process_id: str, link_id: str, mapping: Mapping) -> Response:
    await mapping.delete_link(process_id, link_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/processes/{process_id}/mapping/not-applicable",
    status_code=status.HTTP_201_CREATED,
    summary="Record that a layer does not apply to a task",
)
async def add_exemption(process_id: str, data: ExemptionCreate, mapping: Mapping) -> Exemption:
    return await mapping.add_exemption(process_id, data)


@router.delete(
    "/processes/{process_id}/mapping/not-applicable/{activity_id}/{layer}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Undo a not-applicable decision",
)
async def delete_exemption(
    process_id: str, activity_id: str, layer: Layer, mapping: Mapping
) -> Response:
    await mapping.delete_exemption(process_id, activity_id, layer)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/processes/{process_id}/mapping/suggest",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Let the Agent Mapper suggest links, for all tasks or the given ones",
)
async def suggest(process_id: str, data: SuggestRequest, mapper: Mapper) -> Job:
    return await mapper.start(process_id, data.activity_ids)


@router.get("/processes/{process_id}/mapping/export", summary="The mapping as a JSON file")
async def export_mapping(process_id: str, mapping: Mapping) -> MappingFile:
    return await mapping.export(process_id)


@router.post(
    "/processes/{process_id}/mapping/import",
    summary="Add the links and decisions from an exported file",
)
async def import_mapping(process_id: str, data: MappingFile, mapping: Mapping) -> ImportResult:
    return await mapping.import_file(process_id, data)


@router.get(
    "/projects/{project_id}/targets",
    summary="Symbols, routes, tables and files in the current index that match a query",
)
async def targets(
    project_id: str,
    mapping: Mapping,
    projects: Annotated[ProjectService, Depends(get_project_service)],
    q: Annotated[str, Query(min_length=1, max_length=200)],
    layer: Layer | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> TargetList:
    await projects.get(project_id)
    items = await mapping.targets(project_id, q, str(layer) if layer else None, limit)
    return TargetList(items=items)
