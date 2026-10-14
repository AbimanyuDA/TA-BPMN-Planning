import hashlib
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
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.keyed_locks import KeyedLocks
from app.diff.differ import DiffResult, diff_processes
from app.diff.matcher import MatchSettings
from app.embedding.base import Embedder
from app.processes.discovery import find_bpmn_files, read_project_file
from app.processes.models import (
    BpmnFile,
    DiffRequest,
    Process,
    ProcessCreate,
    ProcessVersion,
    VersionKind,
)
from app.projects.service import ProjectService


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

    async def add(self, project_id: str, data: ProcessCreate) -> Process:
        project = await self._projects.get(project_id)
        if data.source_path is not None:
            raw = await to_thread.run_sync(
                read_project_file, Path(project.root_path), data.source_path
            )
        else:
            raw = (data.xml or "").encode()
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
        )
        text = await to_thread.run_sync(bpmn_text, raw)
        await self._repo.add(process, text, build_activity_graph(bpmn_process))
        return process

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

    async def diff(self, process_id: str, request: DiffRequest) -> DiffResult:
        process = await self.get(process_id)
        baseline = (await self.xml(process_id, "baseline")).encode("utf-8")
        edited = request.to_xml.encode("utf-8")

        def compare() -> DiffResult:
            old, old_warnings = _pick(baseline, process.bpmn_process_id)
            new, new_warnings = _pick(edited, process.bpmn_process_id)
            result = diff_processes(
                old,
                new,
                self._embedder,
                self._match,
                confirmed=request.confirmed,
                rejected=request.rejected,
            )
            parser_warnings = tuple(dict.fromkeys(old_warnings + new_warnings))
            return replace(result, warnings=parser_warnings + result.warnings)

        # One diff per process at a time: a worker thread cannot be cancelled, so fast edits
        # would otherwise pile up work in the thread pool.
        async with self._diff_locks.get(process_id):
            return await to_thread.run_sync(compare)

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
