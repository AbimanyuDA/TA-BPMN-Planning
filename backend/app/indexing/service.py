from dataclasses import dataclass

from app.core.errors import Conflict
from app.embedding.base import Embedder
from app.graphstore.code import Neo4jCodeRepository, SnapshotInfo
from app.graphstore.driver import GraphStore
from app.indexing.pipeline import IndexInputs, run_index
from app.jobs.runner import Job, JobContext, JobRunner
from app.projects.service import ProjectService
from app.search.hybrid import SearchResult, hybrid_search

INDEX_JOB = "index"


@dataclass(frozen=True)
class IndexStatus:
    snapshot: SnapshotInfo | None
    job: Job | None


class IndexService:
    def __init__(
        self,
        projects: ProjectService,
        graph: GraphStore,
        jobs: JobRunner,
        embedder: Embedder,
    ) -> None:
        self._projects = projects
        self._graph = graph
        self._repo = Neo4jCodeRepository(graph)
        self._jobs = jobs
        self._embedder = embedder

    async def start(self, project_id: str) -> Job:
        project = await self._projects.get(project_id)
        inputs = IndexInputs(
            project=project,
            known_trace_ids=await self._trace_ids(project_id),
            embedder=self._embedder,
            model_id=self._embedder.model_id,
        )

        async def work(ctx: JobContext) -> dict[str, object]:
            return await run_index(ctx, self._repo, inputs)

        return self._jobs.start(INDEX_JOB, project_id, work)

    async def status(self, project_id: str) -> IndexStatus:
        await self._projects.get(project_id)
        return IndexStatus(
            snapshot=await self._repo.current(project_id),
            job=self._jobs.latest(project_id, INDEX_JOB),
        )

    async def search(
        self, project_id: str, query: str, layer: str | None, limit: int
    ) -> SearchResult:
        await self._projects.get(project_id)
        snapshot = await self._repo.current(project_id)
        if snapshot is None:
            raise Conflict(
                "This project has not been indexed yet. Run the index first, then search.",
                code="INDEX_MISSING",
            )
        return await hybrid_search(
            self._repo, self._embedder, snapshot.id, query, layer=layer, limit=limit
        )

    async def forget(self, project_id: str) -> None:
        await self._repo.delete_project_index(project_id)

    async def _trace_ids(self, project_id: str) -> frozenset[str]:
        """Element ids of the project's registered processes: the code may cite any of them."""
        result = await self._graph.read(
            """
            MATCH (:Process {project_id: $project_id})-[:HAS_VERSION]->(:ProcessVersion)
                  -[:HAS_ACTIVITY]->(a:Activity)
            WHERE a.bpmn_id IS NOT NULL RETURN DISTINCT a.bpmn_id AS id
            """,
            project_id=project_id,
        )
        return frozenset(r["id"] for r in result.records if len(r["id"]) >= 4)
