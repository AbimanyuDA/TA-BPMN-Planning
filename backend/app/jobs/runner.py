"""Background jobs with progress, for work that takes longer than a request (indexing now, agent
runs later). Jobs live in memory; a restart forgets them, and the index keeps its last snapshot.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from app.core.errors import AppError, Conflict

logger = logging.getLogger(__name__)
JobStatus = Literal["queued", "running", "done", "failed", "cancelled"]
TERMINAL: frozenset[JobStatus] = frozenset({"done", "failed", "cancelled"})


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    project_id: str
    status: JobStatus
    stage: str
    progress: float  # 0..1 within the whole job
    message: str
    created_at: datetime
    finished_at: datetime | None = None
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)


class JobCancelled(Exception):
    pass


class JobContext:
    """What a running job can do: report progress and notice that it was cancelled."""

    def __init__(self, runner: "JobRunner", job_id: str) -> None:
        self._runner = runner
        self.job_id = job_id

    def update(self, stage: str, progress: float, message: str = "") -> None:
        self.check_cancelled()
        self._runner._update(
            self.job_id,
            status="running",
            stage=stage,
            progress=min(max(progress, 0.0), 1.0),
            message=message,
        )

    def check_cancelled(self) -> None:
        if self._runner._cancel_requested.get(self.job_id):
            raise JobCancelled


Work = Callable[[JobContext], Awaitable[dict[str, Any]]]


class JobRunner:
    def __init__(self, *, shutdown_grace: float = 5.0, keep_finished: int = 100) -> None:
        self._jobs: dict[str, Job] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_requested: dict[str, bool] = {}
        # Set and replaced on every change. A subscriber takes the current event before it reads,
        # so it cannot miss a change, and no lock is held while it waits on its client.
        self._changed = asyncio.Event()
        self._shutdown_grace = shutdown_grace
        self._keep_finished = keep_finished

    def start(self, kind: str, project_id: str, work: Work) -> Job:
        running = self.active(project_id, kind)
        if running is not None:
            raise Conflict(
                f"A {kind} job is already running for this project.",
                code="JOB_ALREADY_RUNNING",
                details={"job_id": running.id},
            ) from None
        job = Job(
            id=uuid4().hex,
            kind=kind,
            project_id=project_id,
            status="queued",
            stage="queued",
            progress=0.0,
            message="",
            created_at=datetime.now(UTC),
        )
        self._jobs[job.id] = job
        self._tasks[job.id] = asyncio.create_task(self._run(job.id, work))
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def active(self, project_id: str, kind: str) -> Job | None:
        return next(
            (
                j
                for j in self._jobs.values()
                if j.project_id == project_id and j.kind == kind and j.status not in TERMINAL
            ),
            None,
        )

    def latest(self, project_id: str, kind: str) -> Job | None:
        jobs = [j for j in self._jobs.values() if j.project_id == project_id and j.kind == kind]
        return max(jobs, key=lambda j: j.created_at, default=None)

    def cancel(self, job_id: str) -> None:
        if job_id in self._jobs and self._jobs[job_id].status not in TERMINAL:
            self._cancel_requested[job_id] = True

    async def events(self, job_id: str) -> AsyncIterator[Job]:
        """The job now, then each change, ending after it finishes."""
        last: Job | None = None
        while True:
            changed = self._changed
            job = self._jobs.get(job_id)
            if job is None:
                return
            if job != last:
                last = job
                yield job
                if job.status in TERMINAL:
                    return
                continue
            try:
                await asyncio.wait_for(changed.wait(), timeout=15)
            except TimeoutError:
                yield job  # keep-alive for proxies that close idle streams

    async def stop_project(self, project_id: str) -> None:
        """Cancels the project's running jobs and waits for them, so nothing writes for a project
        that is about to be deleted."""
        ids = [
            job_id
            for job_id, job in self._jobs.items()
            if job.project_id == project_id and job_id in self._tasks
        ]
        for job_id in ids:
            self.cancel(job_id)
        await self._finish([self._tasks[i] for i in ids if i in self._tasks])

    async def stop_kinds(self, project_id: str, kinds: tuple[str, ...]) -> None:
        """Cancels the project's running jobs of these kinds and waits for them."""
        ids = [
            job_id
            for job_id, job in self._jobs.items()
            if job.project_id == project_id and job.kind in kinds and job_id in self._tasks
        ]
        for job_id in ids:
            self.cancel(job_id)
        await self._finish([self._tasks[i] for i in ids if i in self._tasks])

    async def shutdown(self) -> None:
        """Asks every job to stop, then cancels what is still running after a grace period
        (work inside a thread or a long query only notices the flag at its next report)."""
        for job_id in list(self._tasks):
            self.cancel(job_id)
        await self._finish(list(self._tasks.values()))

    async def _finish(self, tasks: list[asyncio.Task[None]]) -> None:
        if not tasks:
            return
        _, pending = await asyncio.wait(tasks, timeout=self._shutdown_grace)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    async def _run(self, job_id: str, work: Work) -> None:
        try:
            result = await work(JobContext(self, job_id))
            self._update(
                job_id, status="done", stage="done", progress=1.0, result=result, finished=True
            )
        except (JobCancelled, asyncio.CancelledError):
            self._update(job_id, status="cancelled", stage="cancelled", finished=True)
        except AppError as exc:
            self._update(job_id, status="failed", stage="failed", error=exc.message, finished=True)
        except Exception as exc:
            logger.exception("Job %s failed", job_id)
            self._update(
                job_id,
                status="failed",
                stage="failed",
                error=f"Unexpected error: {exc}",
                finished=True,
            )
        finally:
            self._tasks.pop(job_id, None)
            self._cancel_requested.pop(job_id, None)

    def _update(self, job_id: str, *, finished: bool = False, **changes: Any) -> None:
        job = self._jobs[job_id]
        if finished:
            changes["finished_at"] = datetime.now(UTC)
        self._jobs[job_id] = replace(job, **changes)
        if finished:
            self._prune()
        self._changed.set()
        self._changed = asyncio.Event()

    def _prune(self) -> None:
        finished = sorted(
            (j for j in self._jobs.values() if j.status in TERMINAL),
            key=lambda j: j.finished_at or j.created_at,
        )
        for job in finished[: max(0, len(finished) - self._keep_finished)]:
            del self._jobs[job.id]
