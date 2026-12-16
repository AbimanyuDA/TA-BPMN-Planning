import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from anyio import to_thread

from app.bpmn.activity_graph import ActivityGraph, build_activity_graph
from app.bpmn.model import BpmnProcess
from app.bpmn.parser import bpmn_text, parse_bpmn
from app.bpmn.relations import GatewayRule, classify_relations
from app.bpmn.stack_overview import StackOverview, stack_overview
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.keyed_locks import KeyedLocks
from app.diff.differ import DiffResult, diff_processes
from app.diff.matcher import Matching, MatchSettings
from app.embedding.base import Embedder
from app.plans.flow import flow_lines
from app.processes.discovery import find_bpmn_files, read_project_file
from app.processes.levels import detect_level
from app.processes.models import (
    BpmnFile,
    DiffRequest,
    Process,
    ProcessCreate,
    ProcessVersion,
    VersionKind,
)
from app.processes.process_map import ProcessMap, build_map
from app.processes.skeleton import skeleton_of
from app.projects.service import ProjectService

logger = logging.getLogger(__name__)


class ProcessRepository(Protocol):
    async def add(self, process: Process, xml: str, activity_graph: ActivityGraph) -> None: ...

    async def save_draft(
        self, process_id: str, version: ProcessVersion, xml: str, graph: ActivityGraph
    ) -> None: ...

    async def list_for_project(self, project_id: str) -> list[Process]: ...

    async def get(self, process_id: str) -> Process | None: ...

    async def find(
        self, project_id: str, source_path: str | None, bpmn_process_id: str
    ) -> Process | None: ...

    async def xml(self, process_id: str, kind: VersionKind) -> str | None: ...

    async def delete_draft(self, process_id: str) -> None: ...

    async def delete(self, process_id: str) -> bool: ...

    async def set_level(self, process_id: str, level: int | None) -> None: ...


@dataclass(frozen=True)
class ProcessGraph:
    activity_graph: ActivityGraph
    gateway_rules: tuple[GatewayRule, ...]
    warnings: tuple[str, ...]


class ProcessService:
    def __init__(
        self,
        projects: ProjectService,
        repo: ProcessRepository,
        embedder: Embedder | None,
        match_settings: MatchSettings,
        *,
        diff_locks: KeyedLocks | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], str] = lambda: uuid4().hex,
    ) -> None:
        self._projects = projects
        self._repo = repo
        self._embedder = embedder
        self._match = match_settings
        self._diff_locks = diff_locks or KeyedLocks()
        self._clock = clock
        self._new_id = new_id

    async def bpmn_files(self, project_id: str) -> list[BpmnFile]:
        project = await self._projects.get(project_id)
        return await to_thread.run_sync(find_bpmn_files, Path(project.root_path))

    async def list_for_project(self, project_id: str) -> list[Process]:
        await self._projects.get(project_id)
        return await self._repo.list_for_project(project_id)

    async def process_map(self, project_id: str, version: VersionKind = "baseline") -> ProcessMap:
        """Which process calls which, read from each baseline's call activities; with "draft",
        from each draft where there is one, which is the project as it is being redesigned."""
        entries: list[tuple[Process, BpmnProcess | None]] = []
        for process in await self.list_for_project(project_id):
            xml = None
            if version == "draft" and process.draft is not None:
                xml = await self._repo.xml(process.id, "draft")
            xml = xml or await self._repo.xml(process.id, "baseline")
            entries.append((process, await to_thread.run_sync(_called_from, xml, process)))
        return build_map(entries)

    async def known_lanes(self, project_id: str) -> set[str]:
        """The actors the system has today: lane names in every baseline of the project."""
        lanes: set[str] = set()
        for process in await self.list_for_project(project_id):
            xml = await self._repo.xml(process.id, "baseline")
            if xml is None:
                continue
            bpmn = await to_thread.run_sync(_called_from, xml, process)
            if bpmn is not None:
                lanes |= {" ".join(e.lane.lower().split()) for e in bpmn.elements if e.lane}
        return lanes

    async def add(self, project_id: str, data: ProcessCreate) -> Process:
        project = await self._projects.get(project_id)
        if data.source_path is not None:
            raw = await to_thread.run_sync(
                read_project_file, Path(project.root_path), data.source_path
            )
        else:
            raw = (data.xml or "").encode()
        design = raw
        if data.new:
            await to_thread.run_sync(_pick, design, data.bpmn_process_id)  # a clear error first
            raw = await to_thread.run_sync(skeleton_of, design, data.bpmn_process_id)
        bpmn_process, _ = await to_thread.run_sync(_pick, raw, data.bpmn_process_id)
        source = data.source_path or data.file_name

        existing = await self._repo.find(project_id, source, data.bpmn_process_id)
        if existing is not None:
            raise Conflict(
                f"Process '{bpmn_process.display_name}' from {source or 'this upload'} is already "
                "part of this project.",
                code="PROCESS_EXISTS",
                details={"process_id": existing.id},
            )
        now = self._clock()
        process = Process(
            id=self._new_id(),
            project_id=project_id,
            bpmn_process_id=bpmn_process.id,
            name=data.name or bpmn_process.display_name,
            source_path=source,
            created_at=now,
            baseline=self._version("baseline", raw, now),
            level=data.level if data.level is not None else detect_level(source, bpmn_process.id),
        )
        text = await to_thread.run_sync(bpmn_text, raw)
        await self._repo.add(process, text, build_activity_graph(bpmn_process))
        if data.new:
            return await self.save_draft(process.id, await to_thread.run_sync(bpmn_text, design))
        return process

    async def set_level(self, process_id: str, level: int | None) -> Process:
        await self.get(process_id)
        await self._repo.set_level(process_id, level)
        return await self.get(process_id)

    async def get(self, process_id: str) -> Process:
        process = await self._repo.get(process_id)
        if process is None:
            raise NotFound(
                f"Process {process_id} does not exist. It may have been removed; "
                "reload the project.",
                code="PROCESS_NOT_FOUND",
                details={"process_id": process_id},
            )
        return process

    async def delete(self, process_id: str) -> None:
        await self.get(process_id)
        await self._repo.delete(process_id)

    async def xml(self, process_id: str, kind: VersionKind) -> str:
        await self.get(process_id)
        xml = await self._repo.xml(process_id, kind)
        if xml is None:
            raise NotFound(f"Process {process_id} has no {kind} yet.", code="VERSION_NOT_FOUND")
        return xml

    async def save_draft(self, process_id: str, xml: str) -> Process:
        process = await self.get(process_id)
        raw = xml.encode("utf-8")
        bpmn_process, _ = await to_thread.run_sync(_pick, raw, process.bpmn_process_id)
        now = self._clock()
        version = self._version(
            "draft", raw, process.draft.created_at if process.draft else now, now
        )
        await self._repo.save_draft(process_id, version, xml, build_activity_graph(bpmn_process))
        return await self.get(process_id)

    async def discard_draft(self, process_id: str) -> Process:
        await self.get(process_id)
        await self._repo.delete_draft(process_id)
        return await self.get(process_id)

    async def graph(self, process_id: str, kind: VersionKind) -> ProcessGraph:
        process = await self.get(process_id)
        raw = (await self.xml(process_id, kind)).encode("utf-8")

        def build() -> ProcessGraph:
            bpmn_process, warnings = _pick(raw, process.bpmn_process_id)
            graph = build_activity_graph(bpmn_process)
            rules = tuple(classify_relations(bpmn_process))
            return ProcessGraph(graph, rules, warnings + graph.warnings)

        return await to_thread.run_sync(build)

    async def flow(self, process_id: str, matching: Matching) -> tuple[str, ...]:
        """The draft in flow order, as the planning agents read it (app.plans.flow)."""
        process = await self.get(process_id)
        raw = (await self.xml(process_id, "draft")).encode("utf-8")
        handling = self._match.stack_handling

        def build() -> tuple[str, ...]:
            draft, _ = _pick(raw, process.bpmn_process_id)
            added = {e.id for e in draft.elements if matching.old_for(e.id) is None}
            return flow_lines(draft, added, handling)

        return await to_thread.run_sync(build)

    async def diff(self, process_id: str, request: DiffRequest) -> DiffResult:
        process = await self.get(process_id)
        baseline = (await self.xml(process_id, "baseline")).encode("utf-8")
        edited = request.to_xml.encode("utf-8")

        def compare() -> DiffResult:
            old, old_warnings = _pick(baseline, process.bpmn_process_id)
            new, new_warnings = _pick(edited, process.bpmn_process_id)
            match = self._match
            if request.stack_handling is not None:
                match = replace(match, stack_handling=request.stack_handling)
            result = diff_processes(
                old,
                new,
                self._embedder,
                match,
                confirmed=request.confirmed,
                rejected=request.rejected,
            )
            parser_warnings = tuple(dict.fromkeys(old_warnings + new_warnings))
            return replace(result, warnings=parser_warnings + result.warnings)

        # One diff per process at a time: a worker thread cannot be cancelled, so fast edits
        # would otherwise pile up work in the thread pool.
        async with self._diff_locks.get(process_id):
            return await to_thread.run_sync(compare)

    async def stacks(self, process_id: str, xml: str) -> StackOverview:
        """The invisible non-prime tasks of the given XML, which may be an unsaved edit."""
        process = await self.get(process_id)
        raw = xml.encode("utf-8")
        handling = self._match.stack_handling

        def build() -> StackOverview:
            bpmn_process, _ = _pick(raw, process.bpmn_process_id)
            return stack_overview(bpmn_process, handling)

        return await to_thread.run_sync(build)

    def _version(
        self,
        kind: VersionKind,
        raw: bytes,
        created_at: datetime,
        updated_at: datetime | None = None,
    ) -> ProcessVersion:
        return ProcessVersion(
            id=self._new_id(),
            kind=kind,
            xml_hash=hashlib.sha256(raw).hexdigest(),
            created_at=created_at,
            updated_at=updated_at or created_at,
        )


def _called_from(xml: str | None, process: Process) -> BpmnProcess | None:
    if xml is None:
        return None
    try:
        return parse_bpmn(xml.encode()).process(process.bpmn_process_id)
    except InvalidInput:
        # A stored version always parsed once; if the parser grew stricter, the map shows the
        # process without its links rather than failing for the whole project.
        logger.warning("Process %s no longer parses; left out of the call links", process.id)
        return None


def _pick(raw: bytes, bpmn_process_id: str) -> tuple[BpmnProcess, tuple[str, ...]]:
    """The process with this id and the parser's warnings. Editors keep process ids, so a draft
    must still contain it."""
    document = parse_bpmn(raw)
    process = document.process(bpmn_process_id)
    if process is not None:
        return process, document.warnings
    available = ", ".join(f"{p.id} ({p.display_name})" for p in document.processes) or "none"
    raise InvalidInput(
        f"The BPMN has no process with id '{bpmn_process_id}'. Processes in it: {available}.",
        code="PROCESS_NOT_IN_FILE",
        details={"available": [p.id for p in document.processes]},
    )
