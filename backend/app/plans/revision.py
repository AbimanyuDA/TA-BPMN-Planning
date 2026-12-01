"""The revision thread of a process's plans: a message is either answered from the plan or turned
into a new version that follows it."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from app.agents.reviser.answers import Classification
from app.agents.reviser.graph import ReviserAgent, ReviserModels, Turn, TurnOutcome
from app.agents.reviser.prompts import PROMPT_VERSION as REVISER_PROMPT
from app.core.errors import AppError, Conflict
from app.jobs.runner import Job, JobCancelled, JobContext, JobRunner
from app.plans.compare import PlanComparison, compare
from app.plans.models import Plan, PlanMessage, PlanRequest, RunInfo, VersionDelta
from app.plans.service import PlanRepository, PlanService, RevisionRequest, plan_job_kind
from app.processes.service import ProcessService

logger = logging.getLogger(__name__)


class MessageRepository(Protocol):
    async def add(self, message: PlanMessage) -> None: ...

    async def list_for_process(self, process_id: str) -> list[PlanMessage]: ...

    async def delete(self, message_id: str) -> None: ...


class RevisionService:
    def __init__(
        self,
        planning: PlanService,
        plans: PlanRepository,
        messages: MessageRepository,
        processes: ProcessService,
        jobs: JobRunner,
        models: Callable[[], ReviserModels],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], str] = lambda: uuid4().hex,
    ) -> None:
        self._planning = planning
        self._plans = plans
        self._messages = messages
        self._processes = processes
        self._jobs = jobs
        self._models = models
        self._clock = clock
        self._new_id = new_id

    async def post(self, plan_id: str, content: str) -> tuple[PlanMessage, Job]:
        """Stores the message and starts the job that answers it. The job shares its kind with
        plan generation, so a revision and a new plan never run at once."""
        plan = await self._planning.get(plan_id)
        process = await self._processes.get(plan.process_id)
        models = self._models()  # raises LLM_NOT_CONFIGURED before anything is stored
        kind = plan_job_kind(process.id)
        running = self._jobs.active(process.project_id, kind)
        if running is not None:
            raise Conflict(
                "A plan is being made or revised for this process. Wait for it to finish.",
                code="JOB_ALREADY_RUNNING",
                details={"job_id": running.id},
            )
        history = tuple(await self._messages.list_for_process(process.id))
        message = PlanMessage(
            id=self._new_id(),
            process_id=process.id,
            plan_id=plan.id,
            plan_version=plan.version,
            role="user",
            content=content,
            created_at=self._clock(),
        )
        await self._messages.add(message)
        turn = Turn(process=process.name, plan=plan, message=content, history=history)

        async def work(ctx: JobContext) -> dict[str, Any]:
            return await self._answer(turn, models, message, ctx)

        try:
            job = self._jobs.start(kind, process.project_id, work)
        except Conflict:
            await self._messages.delete(message.id)
            raise
        return message, job

    async def thread(self, plan_id: str) -> tuple[Plan, list[PlanMessage]]:
        plan = await self._planning.get(plan_id)
        return plan, await self._messages.list_for_process(plan.process_id)

    async def compare(self, plan_id: str, other_id: str) -> PlanComparison:
        return compare(await self._planning.get(plan_id), await self._planning.get(other_id))

    # --- the job ------------------------------------------------------------------------------

    async def _answer(
        self, turn: Turn, models: ReviserModels, asked: PlanMessage, ctx: JobContext
    ) -> dict[str, Any]:
        async def revise(classification: Classification) -> Plan:
            return await self._revision(turn, classification, ctx)

        try:
            outcome = await ReviserAgent(
                turn, models, revise, ctx.update, ctx.check_cancelled
            ).run()
            reply = await self._finish(turn.plan, asked, outcome, ctx, models.classifier.model_id)
        except JobCancelled:
            await self._reply(asked, "Stopped before the reply was ready.", status="failed")
            raise
        except AppError as exc:
            await self._reply(asked, exc.message, status="failed")
            raise
        except Exception:
            logger.exception("Revision of plan %s failed", turn.plan.id)
            await self._reply(
                asked, "Something went wrong; the details are in the server log.", status="failed"
            )
            raise
        return {
            "message_id": reply.id,
            "intent": reply.intent,
            "plan_id": reply.created_plan_id,
            "version": reply.created_version,
        }

    async def _revision(self, turn: Turn, classification: Classification, ctx: JobContext) -> Plan:
        base = turn.plan
        run = await self._planning.prepare(base.process_id, base.request or PlanRequest())
        process = run.process
        if (
            process.draft is None
            or process.draft.xml_hash != base.bpmn_to_hash
            or process.baseline.xml_hash != base.bpmn_from_hash
        ):
            raise Conflict(
                f"The process changed after version {base.version} was made, so it cannot be "
                "revised. Make a new plan for the current draft.",
                code="DRAFT_CHANGED",
            )
        return await self._planning.execute(
            run,
            ctx.update,
            ctx.check_cancelled,
            revision=RevisionRequest(
                base=base,
                message=turn.message,
                constraint=classification.constraint,
                layers=tuple(classification.layers),
            ),
        )

    async def _finish(
        self,
        base: Plan,
        asked: PlanMessage,
        outcome: TurnOutcome,
        ctx: JobContext,
        classifier: str,
    ) -> PlanMessage:
        if outcome.plan is None:
            return await self._reply(
                asked, outcome.answer, intent="question", step_ids=outcome.step_ids
            )
        ctx.update("saving", 0.97, "Saving the new version")
        plan = _with_turn(outcome.plan, outcome, classifier)
        plan = plan.model_copy(update={"version": await self._plans.next_version(base.process_id)})
        await self._plans.add(plan)
        difference = compare(base, plan)
        return await self._reply(
            asked,
            outcome.constraint,
            intent="revise",
            created_plan_id=plan.id,
            created_version=plan.version,
            delta=VersionDelta(
                added=len(difference.added),
                removed=len(difference.removed),
                changed=len(difference.changed),
            ),
        )

    async def _reply(self, asked: PlanMessage, content: str, **fields: Any) -> PlanMessage:
        reply = PlanMessage(
            id=self._new_id(),
            process_id=asked.process_id,
            plan_id=asked.plan_id,
            plan_version=asked.plan_version,
            role="assistant",
            content=content,
            created_at=self._clock(),
            **fields,
        )
        await self._messages.add(reply)
        return reply


def _with_turn(plan: Plan, outcome: TurnOutcome, classifier: str) -> Plan:
    """The new version's run, with the classification that started it counted in."""
    run = plan.run
    usage = outcome.usage
    return plan.model_copy(
        update={
            "run": RunInfo(
                models={**run.models, "classifier": classifier},
                prompt_version=f"{run.prompt_version} {REVISER_PROMPT}",
                input_tokens=run.input_tokens + usage.input_tokens,
                output_tokens=run.output_tokens + usage.output_tokens,
                thinking_tokens=run.thinking_tokens + usage.thinking_tokens,
                calls=run.calls + usage.calls,
                latency_ms=run.latency_ms + sum(t.duration_ms for t in outcome.trace),
                trace=(*outcome.trace, *run.trace),
            )
        }
    )
