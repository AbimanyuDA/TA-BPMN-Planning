from fastapi import APIRouter

from app.api.v1 import (
    eval_report,
    fs,
    health,
    index,
    jobs,
    llm,
    mapping,
    plan_bpmn,
    plans,
    processes,
    project_plans,
    projects,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(projects.router)
api_router.include_router(fs.router)
api_router.include_router(processes.router)
api_router.include_router(index.router)
api_router.include_router(jobs.router)
api_router.include_router(mapping.router)
api_router.include_router(llm.router)
api_router.include_router(plans.router)
api_router.include_router(plan_bpmn.router)
api_router.include_router(project_plans.router)
api_router.include_router(eval_report.router)
