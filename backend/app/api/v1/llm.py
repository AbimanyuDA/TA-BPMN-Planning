from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.llm.base import LLMFailed, LLMNotConfigured, Message, Role
from app.llm.registry import LLMRegistry

router = APIRouter(prefix="/llm", tags=["language models"])


class RoleOut(BaseModel):
    role: Role
    setting: str
    model: str
    provider: str
    ready: bool
    problem: str | None


class LLMStatus(BaseModel):
    roles: list[RoleOut]


class RoleCheck(BaseModel):
    role: Role
    model: str
    ok: bool
    message: str


class LLMCheck(BaseModel):
    roles: list[RoleCheck]


class _Pong(BaseModel):
    reply: str


def get_llms(request: Request) -> LLMRegistry:
    return cast(LLMRegistry, request.app.state.llms)


Registry = Annotated[LLMRegistry, Depends(get_llms)]


@router.get("/status", summary="The model configured for each role; keys are never returned")
async def llm_status(llms: Registry) -> LLMStatus:
    return LLMStatus(roles=[RoleOut(**vars(s)) for s in llms.status()])


@router.post("/check", summary="Send one tiny request per configured role")
async def llm_check(llms: Registry) -> LLMCheck:
    checks: list[RoleCheck] = []
    tried: dict[str, RoleCheck] = {}
    for status in llms.status():
        if not status.ready:
            checks.append(
                RoleCheck(
                    role=status.role,
                    model=status.model,
                    ok=False,
                    message=status.problem or "not configured",
                )
            )
            continue
        if status.model in tried:  # roles often share a model; one call is enough
            checks.append(tried[status.model].model_copy(update={"role": status.role}))
            continue
        try:
            llm = llms.get(status.role)
            await llm.structured(_Pong, [Message("user", 'Reply with JSON {"reply": "ok"}.')])
            check = RoleCheck(role=status.role, model=status.model, ok=True, message="Answered")
        except (LLMFailed, LLMNotConfigured) as exc:
            check = RoleCheck(role=status.role, model=status.model, ok=False, message=exc.message)
        tried[status.model] = check
        checks.append(check)
    return LLMCheck(roles=checks)
