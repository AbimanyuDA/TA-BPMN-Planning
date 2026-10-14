from fastapi import APIRouter

from app.api.v1 import fs, health, index, jobs, llm, mapping, plans, processes, projects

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
