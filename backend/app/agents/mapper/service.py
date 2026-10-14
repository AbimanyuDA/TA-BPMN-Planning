"""Runs the Agent Mapper over a process's tasks as a background job and stores what it finds as
suggestions for a person to confirm."""

import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.agents.mapper.candidates import TaskContext, task_context
from app.agents.mapper.graph import MapperAgent, TaskResult
from app.agents.mapper.prompts import PROMPT_VERSION
from app.agents.mapper.retrieval import CandidateSource
from app.core.errors import Conflict, InvalidInput
from app.jobs.runner import Job, JobContext, JobRunner
from app.llm.base import LLM, LLMFailed, Usage
from app.mapping.ports import CodeLookup, ProcessSource
from app.mapping.service import MappingService
from app.mapping.view import mappable_activities

logger = logging.getLogger(__name__)


def mapping_job_kind(process_id: str) -> str:
    return f"mapping:{process_id}"


class MapperService:
    def __init__(
        self,
        processes: ProcessSource,
        mapping: MappingService,
        code: CodeLookup,
        source: CandidateSource,
        llm: LLM | None,
        jobs: JobRunner,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], str] = lambda: uuid4().hex,
    ) -> None:
        self._processes = processes
        self._mapping = mapping
        self._code = code
        self._source = source
        self._llm = llm
        self._jobs = jobs
        self._clock = clock
        self._new_id = new_id

    def latest(self, project_id: str, process_id: str) -> Job | None:
        return self._jobs.latest(project_id, mapping_job_kind(process_id))

    async def start(self, process_id: str, activity_ids: Sequence[str] | None) -> Job:
        process = await self._processes.get(process_id)
        snapshot = await self._code.snapshot(process.project_id)
        if snapshot is None:
            raise Conflict(
                "Index the project's code before asking for suggestions.", code="INDEX_MISSING"
            )
        graph = (await self._processes.graph(process_id, "baseline")).activity_graph
        task_ids = [a.id for a in mappable_activities(graph)]
        if activity_ids is not None:
            unknown = sorted(set(activity_ids) - set(task_ids))
            if unknown:
                raise InvalidInput(
                    f"The baseline has no task with id {', '.join(unknown)}.",
                    code="ACTIVITY_NOT_FOUND",
                    details={"activity_ids": unknown},
                )
            task_ids = [t for t in task_ids if t in set(activity_ids)]
        tasks = [task_context(graph, t, process.name) for t in task_ids]
        agent = MapperAgent(
            self._source,
            self._llm,
            process_id=process_id,
            snapshot_id=snapshot.id,
            clock=self._clock,
            new_id=self._new_id,
        )

        async def work(ctx: JobContext) -> dict[str, Any]:
            return await self._run(ctx, agent, process_id, tasks)

        return self._jobs.start(mapping_job_kind(process_id), process.project_id, work)

    async def _run(
        self, ctx: JobContext, agent: MapperAgent, process_id: str, tasks: list[TaskContext]
    ) -> dict[str, Any]:
        usage = Usage()
        results: list[TaskResult] = []
        failures: list[dict[str, str]] = []
        stored_links = stored_exemptions = 0
        for index, task in enumerate(tasks):
            ctx.update(
                "mapping", index / max(len(tasks), 1), f"{task.name} ({index + 1} of {len(tasks)})"
            )
            try:
                result = await agent.run(task)
            except LLMFailed as exc:
                failures.append({"activity_id": task.id, "error": exc.message})
                if not results and len(failures) >= min(2, len(tasks)):
                    raise  # the model is not reachable at all; stop instead of failing every task
                continue
            ctx.check_cancelled()
            changes = await self._mapping.apply_suggestions(
                process_id, task.id, result.links, result.exemptions
            )
            stored_links += len(changes.upsert_links)
            stored_exemptions += len(changes.upsert_exemptions)
            usage = usage + result.usage
            results.append(result)
        return {
            "tasks": len(tasks),
            "mapped": len(results),
            "suggested_links": stored_links,
            "suggested_exemptions": stored_exemptions,
            "candidates": sum(len(r.candidates) for r in results),
            "invalid_picks": sum(r.invalid_picks for r in results),
            "checked_by_model": any(r.checked_by_model for r in results),
            "model": self._llm.model_id if self._llm else None,
            "prompt": PROMPT_VERSION,
            "usage": {
                "calls": usage.calls,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            },
            "failures": failures,
        }
