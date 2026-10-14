from collections.abc import Sequence
from typing import Protocol

from app.mapping.changes import MappingChanges
from app.mapping.models import Exemption, Location, Target, TargetOption, TraceLink
from app.mapping.view import SnapshotRef
from app.processes.models import Process, VersionKind
from app.processes.service import ProcessGraph


class ProcessSource(Protocol):
    async def get(self, process_id: str) -> Process: ...

    async def graph(self, process_id: str, kind: VersionKind) -> ProcessGraph: ...


class MappingRepository(Protocol):
    async def links(self, process_id: str) -> list[TraceLink]: ...

    async def exemptions(self, process_id: str) -> list[Exemption]: ...

    async def apply(self, process_id: str, changes: MappingChanges) -> None: ...


class CodeLookup(Protocol):
    """Answers questions about the project's current code index."""

    async def snapshot(self, project_id: str) -> SnapshotRef | None: ...

    async def resolve(self, snapshot_id: str, targets: Sequence[Target]) -> dict[str, Location]:
        """Where each target is now, keyed by `Target.key`. Missing keys no longer exist."""
        ...

    async def options(
        self, snapshot_id: str, query: str, layer: str | None, limit: int
    ) -> list[TargetOption]: ...
