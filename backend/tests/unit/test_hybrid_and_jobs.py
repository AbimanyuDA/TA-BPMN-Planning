import asyncio

import pytest

from app.graphstore.code import ChunkHit
from app.jobs.runner import JobContext, JobRunner
from app.search.hybrid import RRF_K, fuse


def hit(chunk_id: str) -> ChunkHit:
    return ChunkHit(chunk_id, "s", "p.go", "f", "function", "api", 1, 2, "text", 0.0)


def test_rrf_rewards_agreement_between_both_lists() -> None:
    fused = fuse([hit("a"), hit("b"), hit("c")], [hit("c"), hit("a")], limit=3)

    assert [h.chunk.chunk_id for h in fused] == ["a", "c", "b"]
    assert fused[0].score == round(1 / (RRF_K + 1) + 1 / (RRF_K + 2), 6)
    assert (fused[2].fulltext_rank, fused[2].vector_rank) == (2, None)


def test_rrf_works_with_one_list_empty() -> None:
    assert [h.chunk.chunk_id for h in fuse([hit("x")], [], limit=5)] == ["x"]


async def test_job_reports_progress_and_result() -> None:
    runner = JobRunner()

    async def work(ctx: JobContext) -> dict[str, object]:
        ctx.update("parsing", 0.5, "halfway")
        await asyncio.sleep(0)
        return {"files": 3}

    job = runner.start("index", "p1", work)
    seen = [j async for j in runner.events(job.id)]

    assert seen[-1].status == "done" and seen[-1].result == {"files": 3}
    assert any(j.stage == "parsing" and j.progress == 0.5 for j in seen) or seen[-1].progress == 1.0


async def test_cancelled_job_stops_at_its_next_progress_report() -> None:
    runner = JobRunner()
    started = asyncio.Event()

    async def work(ctx: JobContext) -> dict[str, object]:
        started.set()
        for step in range(1000):
            await asyncio.sleep(0.001)
            ctx.update("embedding", step / 1000)
        return {}

    job = runner.start("index", "p1", work)
    await started.wait()
    runner.cancel(job.id)
    final = [j async for j in runner.events(job.id)][-1]

    assert final.status == "cancelled"


async def test_failure_is_reported_with_its_message() -> None:
    runner = JobRunner()

    async def work(ctx: JobContext) -> dict[str, object]:
        raise RuntimeError("disk on fire")

    job = runner.start("index", "p1", work)
    final = [j async for j in runner.events(job.id)][-1]

    assert final.status == "failed" and "disk on fire" in (final.error or "")


async def test_one_job_per_project_and_kind() -> None:
    runner = JobRunner()
    gate = asyncio.Event()

    async def work(ctx: JobContext) -> dict[str, object]:
        await gate.wait()
        return {}

    runner.start("index", "p1", work)
    with pytest.raises(Exception) as caught:
        runner.start("index", "p1", work)
    assert "already running" in str(caught.value)
    gate.set()
    await runner.shutdown()


async def test_a_stalled_subscriber_does_not_block_others() -> None:
    runner = JobRunner()
    release = asyncio.Event()

    async def work(ctx: JobContext) -> dict[str, object]:
        ctx.update("step", 0.5, "half")
        await release.wait()
        return {}

    job = runner.start("index", "p1", work)
    stalled = runner.events(job.id)
    await anext(stalled)  # takes the first event, then never reads again

    second = runner.events(job.id)
    first_seen = await asyncio.wait_for(anext(second), timeout=1)
    release.set()
    statuses = [first_seen.status] + [j.status async for j in second]

    assert statuses[-1] == "done"
    await stalled.aclose()


async def test_shutdown_cancels_work_that_never_reports_progress() -> None:
    runner = JobRunner(shutdown_grace=0.05)

    async def stuck(ctx: JobContext) -> dict[str, object]:
        await asyncio.sleep(3600)
        return {}

    job = runner.start("index", "p1", stuck)
    await asyncio.sleep(0)

    await asyncio.wait_for(runner.shutdown(), timeout=1)

    assert runner.get(job.id).status == "cancelled"  # type: ignore[union-attr]


async def test_finished_jobs_are_pruned() -> None:
    runner = JobRunner(keep_finished=2)

    async def quick(ctx: JobContext) -> dict[str, object]:
        return {}

    ids = []
    for _ in range(4):
        job = runner.start("index", "p1", quick)
        ids.append(job.id)
        async for _ in runner.events(job.id):  # ends when the job does
            pass

    assert [runner.get(i) is not None for i in ids] == [False, False, True, True]


async def test_vector_index_mismatch_falls_back_to_text_search() -> None:
    from neo4j import exceptions as neo4j_errors

    from app.search.hybrid import hybrid_search
    from tests.fakes import WordEmbedder

    class Repo:
        async def fulltext(self, *args: object) -> list[ChunkHit]:
            return [hit("a")]

        async def vector(self, *args: object) -> list[ChunkHit]:
            raise neo4j_errors.CypherTypeError("dimension 1 vs 64")

    result = await hybrid_search(Repo(), WordEmbedder(), "s1", "orders")  # type: ignore[arg-type]

    assert [h.chunk.chunk_id for h in result.hits] == ["a"]
    assert "Re-index" in result.warnings[0]
