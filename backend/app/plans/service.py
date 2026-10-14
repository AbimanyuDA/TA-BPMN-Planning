"""Generating a change plan for a process's saved draft, as a background job."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from app.agents.planner.graph import (
    Models,
    PlannerAgent,
    PlannerRevision,
    PlanningInputs,
    PlanningResult,
    Variant,
)
from app.agents.planner.prompts import PROMPT_VERSION
from app.core.errors import Conflict, NotFound
from app.diff.changes import Change
from app.diff.differ import DiffResult
from app.embedding.base import Embedder
from app.graphstore.code import ChunkHit, Neo4jCodeRepository
from app.jobs.runner import Job, JobContext, JobRunner
from app.mapping.models import LinkView, MappingView
from app.plans.context import affected_tasks, blockers, relevant_links, top_level
from app.plans.evidence import EvidenceBook, Inventory, gather, reread
from app.plans.models import (
    ChangeRef,
    Finding,
    Plan,
    PlanLayer,
    PlanListItem,
    PlanRequest,
    Review,
    RevisionInfo,
    RunInfo,
    Step,
    Validation,
)
from app.processes.models import DiffRequest, Process
from app.processes.service import ProcessService
from app.search.hybrid import hybrid_search


def plan_job_kind(process_id: str) -> str:
    return f"plan:{process_id}"


class PlanRepository(Protocol):
    async def add(self, plan: Plan) -> None: ...

    async def next_version(self, process_id: str) -> int: ...

    async def list_for_process(self, process_id: str) -> list[PlanListItem]: ...

    async def get(self, plan_id: str) -> Plan | None: ...


class MappingReader(Protocol):
    async def view(self, process_id: str) -> MappingView: ...


@dataclass(frozen=True)
class PreparedRun:
    process: Process
    changes: tuple[Change, ...]
    diff: DiffResult
    request: PlanRequest
    snapshot_id: str
    models: Models


@dataclass(frozen=True)
class RevisionRequest:
    """A new version of `base` that follows one more constraint."""

    base: Plan
    message: str
    constraint: str
    layers: tuple[PlanLayer, ...]

    @property
    def constraints(self) -> tuple[str, ...]:
        return (*self.base.constraints, self.constraint)


@dataclass(frozen=True)
class PlanSettings:
    language: str
    token_budget: int


class IndexReader:
    """What the evidence step reads from the code index."""

    def __init__(self, code: Neo4jCodeRepository, embedder: Embedder | None) -> None:
        self._code = code
        self._embedder = embedder

    async def lines(
        self, snapshot_id: str, path: str, start: int, end: int
    ) -> list[tuple[int, str]]:
        return await self._code.lines(snapshot_id, path, start, end)

    async def tables(self, snapshot_id: str, places: list[tuple[str, int]]) -> list[ChunkHit]:
        return await self._code.table_definitions(snapshot_id, places)

    async def search(self, snapshot_id: str, query: str, layer: str, limit: int) -> list[ChunkHit]:
        result = await hybrid_search(
            self._code, self._embedder, snapshot_id, query, layer=layer, limit=limit
        )
        return [hit.chunk for hit in result.hits]


class PlanService:
    def __init__(
        self,
        processes: ProcessService,
        mapping: MappingReader,
        code: Neo4jCodeRepository,
        embedder: Embedder | None,
        plans: PlanRepository,
        jobs: JobRunner,
        settings: PlanSettings,
        models: Callable[[], Models],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._processes = processes
        self._mapping = mapping
        self._code = code
        self._reader = IndexReader(code, embedder)
        self._plans = plans
        self._jobs = jobs
        self._settings = settings
        self._models = models
        self._clock = clock

    async def prepare(self, process_id: str, request: PlanRequest) -> "PreparedRun":
        """The checks before a run: a saved draft that differs from the baseline, no open
        decisions, a code index and a model. Raises with a clear code when one is missing."""
        process = await self._processes.get(process_id)
        if process.draft is None:
            raise Conflict(
                "Save a draft of the process first; the plan is made for the saved draft.",
                code="NO_DRAFT",
            )
        draft_xml = await self._processes.xml(process_id, "draft")
        diff = await self._processes.diff(
            process_id,
            DiffRequest(to_xml=draft_xml, confirmed=request.confirmed, rejected=request.rejected),
        )
        open_items = blockers(diff, request.gateway_notes)
        if open_items:
            raise Conflict(
                "Some decisions only a person can make are still open.",
                code="PLAN_BLOCKED",
                details={"blockers": [vars(b) for b in open_items]},
            )
        changes = tuple(top_level(diff.changes))
        if not changes:
            raise Conflict("The draft does not differ from the baseline.", code="NO_CHANGES")
        snapshot = await self._code.current(process.project_id)
        if snapshot is None:
            raise Conflict("Index the project's code before making a plan.", code="INDEX_MISSING")
        models = self._models()  # raises LLM_NOT_CONFIGURED before any work starts
        return PreparedRun(process, changes, diff, request, snapshot.id, models)

    async def start(self, process_id: str, request: PlanRequest) -> Job:
        run = await self.prepare(process_id, request)

        async def work(ctx: JobContext) -> dict[str, Any]:
            plan = await self.execute(run, ctx.update, ctx.check_cancelled)
            ctx.update("saving", 0.97, "Saving the plan")
            plan = plan.model_copy(
                update={"version": await self._plans.next_version(run.process.id)}
            )
            await self._plans.add(plan)
            return {
                "plan_id": plan.id,
                "version": plan.version,
                "status": plan.status,
                "steps": len(plan.steps),
                "dropped": len(plan.validation.dropped),
            }

        return self._jobs.start(plan_job_kind(process_id), run.process.project_id, work)

    def latest_job(self, process: Process) -> Job | None:
        return self._jobs.latest(process.project_id, plan_job_kind(process.id))

    async def list_for_process(self, process_id: str) -> list[PlanListItem]:
        await self._processes.get(process_id)
        return await self._plans.list_for_process(process_id)

    async def get(self, plan_id: str) -> Plan:
        plan = await self._plans.get(plan_id)
        if plan is None:
            raise NotFound(f"Plan {plan_id} does not exist.", code="PLAN_NOT_FOUND")
        return plan

    # --- the run ------------------------------------------------------------------------------

    async def execute(
        self,
        run: "PreparedRun",
        progress: Callable[[str, float, str], None],
        check_cancelled: Callable[[], None] = lambda: None,
        variant: Variant = "full",
        revision: RevisionRequest | None = None,
    ) -> Plan:
        """Makes the plan, or a revision of one; the caller decides whether to store it
        (experiments do not)."""
        process, changes, diff, request = run.process, run.changes, run.diff, run.request
        started = time.monotonic()
        progress("context", 0.01, "Gathering the code each change touches")
        old = (await self._processes.graph(process.id, "baseline")).activity_graph
        new = (await self._processes.graph(process.id, "draft")).activity_graph
        links = _all_links(await self._mapping.view(process.id))
        files, symbols = await self._code.inventory(run.snapshot_id)
        if not files:
            raise Conflict(
                "The code index was replaced while the plan was being made. Run it again.",
                code="INDEX_CHANGED",
            )
        inventory = Inventory(files, frozenset(symbols))
        book = EvidenceBook()
        contexts = {}
        for change in changes:
            tasks = affected_tasks(change, old, new, diff.matching)
            contexts[change.id] = await gather(
                change, tasks, relevant_links(tasks, links), self._reader, run.snapshot_id, book
            )
        planner_revision = None
        if revision is not None:
            # The earlier steps cite the earlier run's excerpts; read them again from the index.
            for step in revision.base.steps:
                for evidence in step.evidence:
                    await reread(evidence, self._reader, run.snapshot_id, book)
            planner_revision = PlannerRevision(
                previous=revision.base.steps,
                coverage=revision.base.checklist_coverage,
                constraints=revision.constraints,
                layers=revision.layers,
                message=revision.message,
            )
        check_cancelled()

        inputs = PlanningInputs(
            process=process.name,
            language=self._settings.language,
            changes=changes,
            contexts=contexts,
            gateway_notes=request.gateway_notes,
            inventory=inventory,
            book=book,
            token_budget=self._settings.token_budget,
            variant=variant,
            revision=planner_revision,
        )
        result = await PlannerAgent(inputs, run.models, progress, check_cancelled).run()
        return self._plan(run, result, started, revision)

    def _plan(
        self,
        run: PreparedRun,
        result: PlanningResult,
        started: float,
        revision: RevisionRequest | None,
    ) -> Plan:
        process, changes, request, models = run.process, run.changes, run.request, run.models
        assembly, review = result.assembly, result.review
        analyses = result.analyses.values()
        constraints = revision.constraints if revision else ()
        return Plan(
            id=uuid4().hex,
            process_id=process.id,
            version=0,  # given when stored
            parent_version=revision.base.version if revision else None,
            status="partial" if result.partial_reasons else "complete",
            snapshot_id=run.snapshot_id,
            bpmn_from_hash=process.baseline.xml_hash,
            bpmn_to_hash=process.draft.xml_hash if process.draft else "",
            language=self._settings.language,
            summary=review.summary if review else _fallback_summary(changes, assembly.steps),
            changes=tuple(
                ChangeRef(id=c.id, type=c.type, summary=c.summary, needs_human=c.needs_human)
                for c in changes
            ),
            # A revision does not ask the analyst again, so its assumptions and questions stand.
            assumptions=revision.base.assumptions
            if revision
            else _unique(a for x in analyses for a in x.assumptions),
            open_questions=revision.base.open_questions
            if revision
            else _unique(q for x in analyses for q in x.open_questions),
            risks=_unique([*result.risks, *(review.risks if review else [])]),
            user_constraints=(
                *(f"{g}: {n}" for g, n in request.gateway_notes.items()),
                *constraints,
            ),
            steps=tuple(assembly.steps),
            checklist_coverage=tuple(assembly.coverage),
            review=Review(
                findings=(
                    *result.contract_findings,
                    *(
                        Finding(severity=f.severity, message=f.message, step_ids=tuple(f.step_ids))
                        for f in (review.findings if review else [])
                    ),
                ),
                passed_checks=tuple(review.passed_checks) if review else (),
            ),
            validation=Validation(
                dropped=tuple(assembly.dropped),
                notes=tuple([*assembly.notes, *result.partial_reasons]),
            ),
            run=RunInfo(
                models={
                    "analyst": models.analyst.model_id,
                    "planner": models.planner.model_id,
                    "reviewer": models.reviewer.model_id,
                },
                prompt_version=PROMPT_VERSION,
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
                calls=result.usage.calls,
                latency_ms=int((time.monotonic() - started) * 1000),
                trace=tuple(result.trace),
            ),
            created_at=self._clock(),
            request=request,
            constraints=constraints,
            revision=RevisionInfo(
                message=revision.message, constraint=revision.constraint, layers=revision.layers
            )
            if revision
            else None,
        )


def _all_links(view: MappingView) -> list[LinkView]:
    return [link for a in view.activities for layer in a.layers for link in layer.links]


def _unique(values: Any) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v.strip() for v in values if v and v.strip()))


def _fallback_summary(changes: tuple[Change, ...], steps: list[Step]) -> str:
    return f"{len(steps)} steps for {len(changes)} BPMN changes. The review did not run."
