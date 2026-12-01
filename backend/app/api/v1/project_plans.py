from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel

from app.api.deps import get_app_settings, get_graph
from app.api.v1.plans import get_plan_service
from app.api.v1.processes import get_process_service
from app.api.v1.projects import get_project_service
from app.core.config import Settings
from app.graphstore.driver import GraphStore
from app.graphstore.project_plans import Neo4jProjectPlanRepository
from app.jobs.runner import Job, JobRunner
from app.plans.export import file_stem, project_export
from app.plans.handoff import combined, export_zip
from app.plans.models import PlanHistoryItem, ProjectPlan, ProjectPlanListItem
from app.plans.project import ProjectPlanService
from app.plans.service import PlanService
from app.processes.service import ProcessService
from app.projects.service import ProjectService

router = APIRouter(tags=["project plans"])


class ProjectPlanList(BaseModel):
    items: list[ProjectPlanListItem]
    job: Job | None


class PlanHistory(BaseModel):
    items: list[PlanHistoryItem]


def get_project_plan_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    planning: Annotated[PlanService, Depends(get_plan_service)],
    processes: Annotated[ProcessService, Depends(get_process_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ProjectPlanService:
    return ProjectPlanService(
        planning,
        processes,
        Neo4jProjectPlanRepository(graph),
        cast(JobRunner, request.app.state.jobs),
        settings.plan_language,
    )


Service = Annotated[ProjectPlanService, Depends(get_project_plan_service)]
Projects = Annotated[ProjectService, Depends(get_project_service)]
Planning = Annotated[PlanService, Depends(get_plan_service)]
Processes = Annotated[ProcessService, Depends(get_process_service)]


@router.post(
    "/projects/{project_id}/project-plans",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Plan every process that has a draft, L0 first, in the background",
)
async def create_project_plan(project_id: str, service: Service, projects: Projects) -> Job:
    await projects.get(project_id)
    return await service.start(project_id)


@router.get("/projects/{project_id}/project-plans", summary="Project plans and the latest job")
async def list_project_plans(
    project_id: str, service: Service, projects: Projects
) -> ProjectPlanList:
    await projects.get(project_id)
    return ProjectPlanList(
        items=await service.list_for_project(project_id), job=service.latest_job(project_id)
    )


@router.get("/project-plans/{plan_id}", summary="One project plan")
async def get_project_plan(plan_id: str, service: Service) -> ProjectPlan:
    return await service.get(plan_id)


@router.get("/projects/{project_id}/plans", summary="Every plan of every process, newest first")
async def plan_history(project_id: str, service: Service, projects: Projects) -> PlanHistory:
    await projects.get(project_id)
    return PlanHistory(items=await service.history(project_id))


@router.get(
    "/project-plans/{plan_id}/markdown",
    response_class=PlainTextResponse,
    summary="Every process plan of the project plan as one Markdown file, by service",
)
async def project_plan_markdown(
    plan_id: str,
    service: Service,
    planning: Planning,
    processes: Processes,
    projects: Projects,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> PlainTextResponse:
    project_plan = await service.get(plan_id)
    sources, origin = await project_export(
        project_plan, planning, processes, projects, settings.plan_language
    )
    name = file_stem((await projects.get(project_plan.project_id)).name, f"v{project_plan.version}")
    return PlainTextResponse(
        combined(sources, origin),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.md"'},
    )


@router.get(
    "/project-plans/{plan_id}/export.zip",
    response_class=Response,
    summary="The project plan as Markdown per service (README plus one file per service), zipped",
)
async def project_plan_zip(
    plan_id: str,
    service: Service,
    planning: Planning,
    processes: Processes,
    projects: Projects,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Response:
    project_plan = await service.get(plan_id)
    sources, origin = await project_export(
        project_plan, planning, processes, projects, settings.plan_language
    )
    name = file_stem((await projects.get(project_plan.project_id)).name, f"v{project_plan.version}")
    return Response(
        export_zip(sources, origin),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )
