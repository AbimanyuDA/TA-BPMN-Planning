from fastapi import APIRouter

from app.api.v1.plans import Service
from app.plans.models import PlanBpmn

router = APIRouter(tags=["plans"])


@router.get("/plans/{plan_id}/bpmn", summary="The baseline and draft BPMN a plan was made from")
async def get_plan_bpmn(plan_id: str, service: Service) -> PlanBpmn:
    return await service.bpmn(plan_id)
