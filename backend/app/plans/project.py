"""Planning a whole project: every process that has a draft, from L0 down, as one background job.

Each changed process is planned exactly as it would be on its own page, and a process whose plan
would not change reuses its latest plan, so planning the project again after one edit only pays
for that edit. The project plan itself records which plan answers which process and what the
call links say across levels; no model writes any of it."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from app.core.errors import AppError, NotFound
from app.jobs.runner import Job, JobContext, JobRunner
from app.plans.coordination import conflict_notices, elsewhere_lines
from app.plans.models import (
    Plan,
    PlanHistoryItem,
    PlanRequest,
    ProjectPlan,
    ProjectPlanItem,
    ProjectPlanListItem,
    ProjectPlanOutcome,
)
from app.plans.notices import map_notices
from app.plans.service import PlanService, PreparedRun
from app.processes.models import Process
from app.processes.service import ProcessService

logger = logging.getLogger(__name__)

# Without these nothing can be planned; the run stops before it starts instead of failing for
# every process in turn.
_FATAL = frozenset({"INDEX_MISSING", "LLM_NOT_CONFIGURED"})


def project_plan_job_kind(project_id: str) -> str:
    return f"project-plan:{project_id}"


class ProjectPlanRepository(Protocol):
    async def add(self, plan: ProjectPlan) -> None: ...

    async def next_version(self, project_id: str) -> int: ...

    async def list_for_project(self, project_id: str) -> list[ProjectPlanListItem]: ...

    async def get(self, plan_id: str) -> ProjectPlan | None: ...

    async def history(self, project_id: str) -> list[PlanHistoryItem]: ...


class ProjectPlanService:
    def __init__(
        self,
        planning: PlanService,
        processes: ProcessService,
        repo: ProjectPlanRepository,
        jobs: JobRunner,
        language: str,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._planning = planning
        self._processes = processes
        self._repo = repo
        self._jobs = jobs
        self._language = language
        self._clock = clock

    async def start(self, project_id: str) -> Job:
        """Checks every process first, so what cannot be planned at all fails at once."""
        # The most detailed level first: an L3 action says what the code needs, so the levels
        # above it hear what it planned instead of planning the same thing with less detail.
        processes = sorted(
            await self._processes.list_for_project(project_id),
            key=lambda p: (p.level is None, -(p.level or 0), p.name.lower()),
        )
        todo: list[tuple[Process, PreparedRun | ProjectPlanItem]] = []
        for process in processes:
            todo.append((process, await self._prepare(process)))

        async def work(ctx: JobContext) -> dict[str, Any]:
            items, plans = await self._run(todo, ctx)
            ctx.update("saving", 0.98, "Saving the project plan")
            process_map = await self._processes.process_map(project_id, "draft")
            plan = ProjectPlan(
                id=uuid4().hex,
                project_id=project_id,
                version=await self._repo.next_version(project_id),
                created_at=self._clock(),
                items=tuple(items),
                notices=(
                    *conflict_notices(plans, self._language),
                    *map_notices(process_map, self._language),
                ),
            )
            await self._repo.add(plan)
            return {"project_plan_id": plan.id, "version": plan.version}

        return self._jobs.start(project_plan_job_kind(project_id), project_id, work)

    async def _prepare(self, process: Process) -> PreparedRun | ProjectPlanItem:
        if process.draft is None:
            return _item(process, "no_draft")
        # The decisions and gateway notes of the latest plan still hold for the same draft.
        latest = await self._planning.latest_original(process.id)
        request = latest.request if latest and latest.request else PlanRequest()
        try:
            return await self._planning.prepare(process.id, request)
        except AppError as error:
            if error.code in _FATAL:
                raise
            if error.code == "NO_CHANGES":
                return _item(process, "no_changes")
            return _item(process, "blocked", message=error.message)

    async def _run(
        self, todo: list[tuple[Process, PreparedRun | ProjectPlanItem]], ctx: JobContext
    ) -> tuple[list[ProjectPlanItem], list[tuple[str, Plan]]]:
        runs = sum(isinstance(t, PreparedRun) for _, t in todo)
        items: list[ProjectPlanItem] = []
        plans: list[tuple[str, Plan]] = []
        elsewhere: list[str] = []
        for process, prepared in todo:
            ctx.check_cancelled()
            if not isinstance(prepared, PreparedRun):
                items.append(prepared)
                continue
            run = self._planning.with_elsewhere(prepared, tuple(elsewhere))
            item, plan = await self._one(process, run, ctx, len(plans), runs)
            items.append(item)
            if plan is not None:
                plans.append((process.name, plan))
                elsewhere += elsewhere_lines(process.name, plan)
        return items, plans

    async def _one(
        self, process: Process, run: PreparedRun, ctx: JobContext, done: int, runs: int
    ) -> tuple[ProjectPlanItem, Plan | None]:
        earlier = await self._planning.unchanged(run)
        if earlier is not None:
            item = _item(
                process,
                "reused",
                plan_id=earlier.id,
                version=earlier.version,
                steps=len(earlier.steps),
            )
            return item, earlier
        label = f"{process.name} ({done + 1} of {runs})"

        def progress(stage: str, value: float, message: str) -> None:
            ctx.update(stage, 0.95 * (done + value) / runs, f"{label}: {message}")

        try:
            plan = await self._planning.execute(run, progress, ctx.check_cancelled)
            plan = await self._planning.save(plan)
        except AppError as error:
            logger.warning("project plan: %s failed: %s", process.id, error.message)
            return _item(process, "failed", message=error.message), None
        item = _item(
            process, "planned", plan_id=plan.id, version=plan.version, steps=len(plan.steps)
        )
        return item, plan

    def latest_job(self, project_id: str) -> Job | None:
        return self._jobs.latest(project_id, project_plan_job_kind(project_id))

    async def list_for_project(self, project_id: str) -> list[ProjectPlanListItem]:
        return await self._repo.list_for_project(project_id)

    async def history(self, project_id: str) -> list[PlanHistoryItem]:
        return await self._repo.history(project_id)

    async def get(self, plan_id: str) -> ProjectPlan:
        plan = await self._repo.get(plan_id)
        if plan is None:
            raise NotFound(f"Project plan {plan_id} does not exist.", code="PROJECT_PLAN_NOT_FOUND")
        return plan


def _item(process: Process, outcome: ProjectPlanOutcome, **fields: Any) -> ProjectPlanItem:
    return ProjectPlanItem(
        process_id=process.id,
        process_name=process.name,
        bpmn_process_id=process.bpmn_process_id,
        level=process.level,
        outcome=outcome,
        **fields,
    )
