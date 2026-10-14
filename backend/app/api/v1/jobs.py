import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import StreamingResponse

from app.core.errors import NotFound
from app.jobs.runner import Job, JobRunner

router = APIRouter(prefix="/jobs", tags=["jobs"])


def get_jobs(request: Request) -> JobRunner:
    return cast(JobRunner, request.app.state.jobs)


Jobs = Annotated[JobRunner, Depends(get_jobs)]


def _job(jobs: JobRunner, job_id: str) -> Job:
    job = jobs.get(job_id)
    if job is None:
        raise NotFound(
            f"Job {job_id} is not known. Jobs are kept until the backend restarts.",
            code="JOB_NOT_FOUND",
        )
    return job


@router.get("/{job_id}", summary="Status and progress of a background job")
async def get_job(job_id: str, jobs: Jobs) -> Job:
    return _job(jobs, job_id)


@router.get("/{job_id}/events", summary="Server-sent events with the job's progress until it ends")
async def job_events(job_id: str, jobs: Jobs) -> StreamingResponse:
    _job(jobs, job_id)

    async def stream() -> AsyncIterator[str]:
        async for job in jobs.events(job_id):
            yield f"data: {json.dumps(asdict(job), default=str)}\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@router.post("/{job_id}/cancel", status_code=status.HTTP_202_ACCEPTED, summary="Ask a job to stop")
async def cancel_job(job_id: str, jobs: Jobs) -> Response:
    _job(jobs, job_id)
    jobs.cancel(job_id)
    return Response(status_code=status.HTTP_202_ACCEPTED)
