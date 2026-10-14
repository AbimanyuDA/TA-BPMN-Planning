from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app.api.deps import get_graph
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.graphstore.projects import Neo4jProjectRepository
from app.jobs.runner import JobRunner
from app.projects.models import Project, ProjectCreate, ProjectUpdate
from app.projects.service import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectList(BaseModel):
    items: list[Project]


def get_project_service(graph: Annotated[GraphStore, Depends(get_graph)]) -> ProjectService:
    return ProjectService(Neo4jProjectRepository(graph))


Service = Annotated[ProjectService, Depends(get_project_service)]


@router.get("", summary="List projects, newest first")
async def list_projects(service: Service) -> ProjectList:
    return ProjectList(items=await service.list_all())


@router.post("", status_code=status.HTTP_201_CREATED, summary="Register a project folder")
async def create_project(body: ProjectCreate, service: Service) -> Project:
    return await service.create(body)


@router.get("/{project_id}", summary="Get one project")
async def get_project(project_id: str, service: Service) -> Project:
    return await service.get(project_id)


@router.patch("/{project_id}", summary="Rename a project or change its layer rules")
async def update_project(project_id: str, body: ProjectUpdate, service: Service) -> Project:
    return await service.update(project_id, body)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget a project (the folder on disk is left untouched)",
)
async def delete_project(
    project_id: str,
    service: Service,
    graph: Annotated[GraphStore, Depends(get_graph)],
    request: Request,
) -> Response:
    await service.get(project_id)
    # A running index or mapping job would otherwise keep writing after the project is gone.
    await cast(JobRunner, request.app.state.jobs).stop_project(project_id)
    await Neo4jCodeRepository(graph).delete_project_index(project_id)
    await service.delete(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
