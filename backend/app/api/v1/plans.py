from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel

from app.agents.planner.graph import Models
from app.agents.reviser.graph import ReviserModels
from app.api.deps import get_app_settings, get_graph
from app.api.v1.mapping import get_mapping_service
from app.api.v1.processes import get_process_service
from app.api.v1.projects import get_project_service
from app.core.config import Settings
from app.embedding.base import Embedder
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.graphstore.messages import Neo4jMessageRepository
from app.graphstore.plans import Neo4jPlanRepository
from app.jobs.runner import Job, JobRunner
from app.llm.registry import LLMRegistry
from app.mapping.service import MappingService
from app.plans.compare import PlanComparison
from app.plans.export import file_stem, plan_export
from app.plans.handoff import export_zip
from app.plans.markdown import render
from app.plans.models import MessageRequest, Plan, PlanListItem, PlanMessage, PlanRequest
from app.plans.revision import RevisionService
from app.plans.service import PlanService, PlanSettings
from app.processes.service import ProcessService
from app.projects.service import ProjectService

router = APIRouter(tags=["plans"])


class PlanList(BaseModel):
    items: list[PlanListItem]
    job: Job | None


class Thread(BaseModel):
    items: list[PlanMessage]
    job: Job | None


class PostedMessage(BaseModel):
    message: PlanMessage
    job: Job


def get_plan_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    processes: Annotated[ProcessService, Depends(get_process_service)],
    mapping: Annotated[MappingService, Depends(get_mapping_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> PlanService:
    state = request.app.state
    llms = cast(LLMRegistry, state.llms)
    return PlanService(
        processes,
        mapping,
        Neo4jCodeRepository(graph),
        cast(Embedder, state.code_embedder),
        Neo4jPlanRepository(graph),
        cast(JobRunner, state.jobs),
        PlanSettings(language=settings.plan_language, token_budget=settings.plan_token_budget),
        lambda: Models(
            analyst=llms.get("fast"), planner=llms.get("planner"), reviewer=llms.get("reviewer")
        ),
    )


Service = Annotated[PlanService, Depends(get_plan_service)]
Processes = Annotated[ProcessService, Depends(get_process_service)]
Projects = Annotated[ProjectService, Depends(get_project_service)]


def get_revision_service(
    request: Request,
    graph: Annotated[GraphStore, Depends(get_graph)],
    planning: Service,
    processes: Processes,
) -> RevisionService:
    llms = cast(LLMRegistry, request.app.state.llms)
    return RevisionService(
        planning,
        Neo4jPlanRepository(graph),
        Neo4jMessageRepository(graph),
        processes,
        cast(JobRunner, request.app.state.jobs),
        lambda: ReviserModels(classifier=llms.get("fast"), answerer=llms.get("planner")),
    )


Revisions = Annotated[RevisionService, Depends(get_revision_service)]


@router.post(
    "/processes/{process_id}/plans",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Make a change plan for the saved draft, in the background",
)
async def create_plan(process_id: str, body: PlanRequest, service: Service) -> Job:
    return await service.start(process_id, body)


@router.get("/processes/{process_id}/plans", summary="Plan versions and the latest plan job")
async def list_plans(process_id: str, service: Service, processes: Processes) -> PlanList:
    process = await processes.get(process_id)
    return PlanList(
        items=await service.list_for_process(process_id), job=service.latest_job(process)
    )


@router.get("/plans/{plan_id}", summary="One plan")
async def get_plan(plan_id: str, service: Service) -> Plan:
    return await service.get(plan_id)


@router.get(
    "/plans/{plan_id}/markdown",
    response_class=PlainTextResponse,
    summary="The plan rendered as Markdown",
)
async def plan_markdown(plan_id: str, service: Service, processes: Processes) -> PlainTextResponse:
    plan = await service.get(plan_id)
    process = await processes.get(plan.process_id)
    return PlainTextResponse(
        render(plan, process.name),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="plan-v{plan.version}.md"'},
    )


@router.get(
    "/plans/{plan_id}/export.zip",
    response_class=Response,
    summary="The plan as Markdown per service (README plus one file per service), zipped",
)
async def plan_export_zip(
    plan_id: str, service: Service, processes: Processes, projects: Projects
) -> Response:
    plan = await service.get(plan_id)
    sources, origin = await plan_export(plan, processes, projects)
    process = await processes.get(plan.process_id)
    name = file_stem(process.bpmn_process_id, f"plan-v{plan.version}")
    return Response(
        export_zip(sources, origin),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )


@router.post(
    "/plans/{plan_id}/messages",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ask about a plan or ask for a change; a change makes a new version, in the background",
)
async def post_message(plan_id: str, body: MessageRequest, revisions: Revisions) -> PostedMessage:
    message, job = await revisions.post(plan_id, body.content)
    return PostedMessage(message=message, job=job)


@router.get("/plans/{plan_id}/messages", summary="The revision thread of the plan's process")
async def list_messages(
    plan_id: str, revisions: Revisions, service: Service, processes: Processes
) -> Thread:
    plan, messages = await revisions.thread(plan_id)
    process = await processes.get(plan.process_id)
    return Thread(items=messages, job=service.latest_job(process))


@router.get(
    "/plans/{plan_id}/compare/{other_id}",
    summary="Steps added, removed and changed from one version to another",
)
async def compare_plans(plan_id: str, other_id: str, revisions: Revisions) -> PlanComparison:
    return await revisions.compare(plan_id, other_id)
