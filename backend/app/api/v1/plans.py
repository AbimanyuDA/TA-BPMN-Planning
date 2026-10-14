from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.agents.planner.graph import Models
from app.api.deps import get_app_settings, get_graph
from app.api.v1.mapping import get_mapping_service
from app.api.v1.processes import get_process_service
from app.core.config import Settings
from app.embedding.base import Embedder
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.graphstore.plans import Neo4jPlanRepository
from app.jobs.runner import Job, JobRunner
from app.llm.registry import LLMRegistry
from app.mapping.service import MappingService
from app.plans.markdown import render
from app.plans.models import Plan, PlanListItem, PlanRequest
from app.plans.service import PlanService, PlanSettings
from app.processes.service import ProcessService

router = APIRouter(tags=["plans"])


class PlanList(BaseModel):
    items: list[PlanListItem]
    job: Job | None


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
