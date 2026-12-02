from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel

from app.api.deps import get_app_settings, get_graph
from app.api.v1.projects import get_project_service
from app.bpmn.stack_overview import StackOverview
from app.core.config import Settings
from app.core.keyed_locks import KeyedLocks
from app.diff.differ import DiffResult
from app.diff.matcher import MatchSettings
from app.embedding.base import Embedder
from app.graphstore.driver import GraphStore
from app.graphstore.processes import Neo4jProcessRepository
from app.jobs.runner import JobRunner
from app.processes.models import (
    BpmnFile,
    DiffRequest,
    DraftUpdate,
    Process,
    ProcessCreate,
    ProcessUpdate,
    StacksRequest,
    VersionKind,
)
from app.processes.process_map import ProcessMap
from app.processes.service import ProcessGraph, ProcessService
from app.projects.service import ProjectService

router = APIRouter(tags=["processes"])


class ProcessList(BaseModel):
    items: list[Process]


class BpmnFileList(BaseModel):
    items: list[BpmnFile]


class ProcessXml(BaseModel):
    xml: str


def get_process_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    projects: Annotated[ProjectService, Depends(get_project_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ProcessService:
    embedder = cast(Embedder | None, request.app.state.embedder)
    match = MatchSettings(
        settings.match_threshold, settings.match_ambiguous_from, settings.stack_handling
    )
    locks = cast(KeyedLocks, request.app.state.diff_locks)
    return ProcessService(
        projects, Neo4jProcessRepository(graph), embedder, match, diff_locks=locks
    )


Service = Annotated[ProcessService, Depends(get_process_service)]
Version = Annotated[VersionKind, Query(description="baseline or draft")]


@router.get("/projects/{project_id}/bpmn-files", summary="BPMN files found in the project folder")
async def bpmn_files(project_id: str, service: Service) -> BpmnFileList:
    return BpmnFileList(items=await service.bpmn_files(project_id))


@router.get("/projects/{project_id}/processes", summary="Processes registered for a project")
async def list_processes(project_id: str, service: Service) -> ProcessList:
    return ProcessList(items=await service.list_for_project(project_id))


@router.post(
    "/projects/{project_id}/processes",
    status_code=status.HTTP_201_CREATED,
    summary="Register a process; its current BPMN becomes the baseline",
)
async def add_process(project_id: str, body: ProcessCreate, service: Service) -> Process:
    return await service.add(project_id, body)


@router.get(
    "/projects/{project_id}/process-map",
    summary="Which registered process calls which, through call activities",
)
async def process_map(
    project_id: str, service: Service, version: Version = "baseline"
) -> ProcessMap:
    return await service.process_map(project_id, version)


@router.get("/processes/{process_id}", summary="One process with its baseline and draft")
async def get_process(process_id: str, service: Service) -> Process:
    return await service.get(process_id)


@router.patch("/processes/{process_id}", summary="Put a process on another level, or none")
async def update_process(process_id: str, body: ProcessUpdate, service: Service) -> Process:
    return await service.set_level(process_id, body.level)


@router.delete("/processes/{process_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_process(process_id: str, service: Service, request: Request) -> Response:
    process = await service.get(process_id)
    # Planning and mapping jobs would otherwise keep calling a paid model for nothing.
    await cast(JobRunner, request.app.state.jobs).stop_kinds(
        process.project_id, (f"plan:{process_id}", f"mapping:{process_id}")
    )
    await service.delete(process_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/processes/{process_id}/xml", summary="BPMN XML of the baseline or the draft")
async def process_xml(
    process_id: str, service: Service, version: Version = "baseline"
) -> ProcessXml:
    return ProcessXml(xml=await service.xml(process_id, version))


@router.get("/processes/{process_id}/graph", summary="Activity graph and gateway rules")
async def process_graph(
    process_id: str, service: Service, version: Version = "baseline"
) -> ProcessGraph:
    return await service.graph(process_id, version)


@router.put("/processes/{process_id}/draft", summary="Save the edited BPMN as the draft")
async def save_draft(process_id: str, body: DraftUpdate, service: Service) -> Process:
    return await service.save_draft(process_id, body.xml)


@router.delete("/processes/{process_id}/draft", summary="Throw the draft away")
async def discard_draft(process_id: str, service: Service) -> Process:
    return await service.discard_draft(process_id)


@router.post(
    "/processes/{process_id}/diff",
    summary="Changes from the baseline to the given BPMN (nothing is stored)",
)
async def diff(process_id: str, body: DiffRequest, service: Service) -> DiffResult:
    return await service.diff(process_id, body)


@router.post(
    "/processes/{process_id}/stacks",
    summary="Invisible non-prime tasks (τ) in the given BPMN, which may be an unsaved edit",
)
async def stacks(process_id: str, body: StacksRequest, service: Service) -> StackOverview:
    return await service.stacks(process_id, body.xml)
