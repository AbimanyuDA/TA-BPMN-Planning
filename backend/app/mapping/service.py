from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import uuid4

from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.keyed_locks import KeyedLocks
from app.core.layers import Layer
from app.mapping.changes import MappingChanges, merge_suggestions
from app.mapping.models import (
    MAPPED_LAYERS,
    Exemption,
    ExemptionCreate,
    LinkCreate,
    LinkUpdate,
    LinkView,
    MappingView,
    TargetOption,
    TraceLink,
    exemption_identity,
    link_identity,
)
from app.mapping.ports import CodeLookup, MappingRepository, ProcessSource
from app.mapping.transfer import (
    ExportedExemption,
    ExportedLink,
    ExportedProcess,
    ImportResult,
    MappingFile,
)
from app.mapping.view import MappableActivity, SnapshotRef, build_view, link_view
from app.mapping.view import mappable_activities as activities_of
from app.processes.models import Process


class MappingService:
    def __init__(
        self,
        processes: ProcessSource,
        repo: MappingRepository,
        code: CodeLookup,
        locks: KeyedLocks,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], str] = lambda: uuid4().hex,
    ) -> None:
        self._processes = processes
        self._repo = repo
        self._code = code
        self._locks = locks
        self._clock = clock
        self._new_id = new_id

    # --- reading ------------------------------------------------------------------------------

    async def view(self, process_id: str) -> MappingView:
        process = await self._processes.get(process_id)
        activities = await self.activities(process_id)
        links = await self._repo.links(process_id)
        snapshot = await self._code.snapshot(process.project_id)
        locations = (
            await self._code.resolve(snapshot.id, [link.target for link in links])
            if snapshot
            else {}
        )
        return build_view(
            process_id,
            activities,
            links,
            await self._repo.exemptions(process_id),
            locations,
            snapshot,
        )

    async def activities(self, process_id: str) -> list[MappableActivity]:
        graph = await self._processes.graph(process_id, "baseline")
        return activities_of(graph.activity_graph)

    async def targets(
        self, project_id: str, query: str, layer: str | None, limit: int
    ) -> list[TargetOption]:
        snapshot = await self._code.snapshot(project_id)
        if snapshot is None:
            raise _index_missing()
        return await self._code.options(snapshot.id, query, layer, limit)

    # --- editing ------------------------------------------------------------------------------

    async def add_link(self, process_id: str, data: LinkCreate) -> LinkView:
        process = await self._processes.get(process_id)
        await self._require_activity(process_id, data.activity_id)
        snapshot = await self._require_target(process, data)
        now = self._clock()
        async with self._locks.get(process_id):
            existing = await self._find_identity(
                process_id, link_identity(process_id, data.activity_id, data.layer, data.target)
            )
            link = TraceLink(
                id=existing.id if existing else self._new_id(),
                process_id=process_id,
                activity_id=data.activity_id,
                layer=data.layer,
                target=data.target,
                status="confirmed",
                source="manual",
                confidence=None,
                reason=data.reason,
                created_at=existing.created_at if existing else now,
                updated_at=now,
            )
            await self._repo.apply(process_id, MappingChanges(upsert_links=(link,)))
        return await self._link_view(link, snapshot)

    async def update_link(self, process_id: str, link_id: str, data: LinkUpdate) -> LinkView:
        process = await self._processes.get(process_id)
        async with self._locks.get(process_id):
            current = await self._link(process_id, link_id)
            changes: dict[str, object] = {"updated_at": self._clock()}
            if data.status is not None:
                changes["status"] = data.status
            if data.reason is not None:
                changes["reason"] = data.reason
            if data.target is not None and data.target != current.target:
                await self._require_target(
                    process,
                    LinkCreate(
                        activity_id=current.activity_id, layer=current.layer, target=data.target
                    ),
                )
                identity = link_identity(
                    process_id, current.activity_id, current.layer, data.target
                )
                if await self._find_identity(process_id, identity):
                    raise Conflict(
                        "This step already has a link to that code in this layer.",
                        code="LINK_EXISTS",
                    )
                # Pointing a link somewhere else is a decision made by hand.
                changes |= {"target": data.target, "source": "manual", "confidence": None}
                changes.setdefault("status", "confirmed")
            updated = current.model_copy(update=changes)
            await self._repo.apply(process_id, MappingChanges(upsert_links=(updated,)))
        snapshot = await self._code.snapshot(process.project_id)
        return await self._link_view(updated, snapshot)

    async def delete_link(self, process_id: str, link_id: str) -> None:
        await self._processes.get(process_id)
        async with self._locks.get(process_id):
            await self._link(process_id, link_id)
            await self._repo.apply(process_id, MappingChanges(delete_links=(link_id,)))

    async def add_exemption(self, process_id: str, data: ExemptionCreate) -> Exemption:
        await self._processes.get(process_id)
        await self._require_activity(process_id, data.activity_id)
        now = self._clock()
        exemption = Exemption(
            process_id=process_id,
            activity_id=data.activity_id,
            layer=data.layer,
            status="confirmed",
            source="manual",
            reason=data.reason,
            created_at=now,
            updated_at=now,
        )
        async with self._locks.get(process_id):
            await self._repo.apply(process_id, MappingChanges(upsert_exemptions=(exemption,)))
        return exemption

    async def delete_exemption(self, process_id: str, activity_id: str, layer: Layer) -> None:
        await self._processes.get(process_id)
        identity = exemption_identity(process_id, activity_id, layer)
        async with self._locks.get(process_id):
            if not any(e.identity == identity for e in await self._repo.exemptions(process_id)):
                raise NotFound(
                    f"Layer {layer} of step {activity_id} is not marked as not applicable.",
                    code="EXEMPTION_NOT_FOUND",
                )
            await self._repo.apply(process_id, MappingChanges(delete_exemptions=(identity,)))

    async def apply_suggestions(
        self,
        process_id: str,
        activity_id: str,
        links: Sequence[TraceLink],
        exemptions: Sequence[Exemption],
    ) -> MappingChanges:
        """Used by the Agent Mapper: swaps a task's suggestions for new ones, see
        `merge_suggestions` for what is kept."""
        async with self._locks.get(process_id):
            changes = merge_suggestions(
                activity_id,
                await self._repo.links(process_id),
                await self._repo.exemptions(process_id),
                links,
                exemptions,
                self._clock(),
            )
            if not changes.empty:
                await self._repo.apply(process_id, changes)
        return changes

    # --- import and export --------------------------------------------------------------------

    async def export(self, process_id: str) -> MappingFile:
        process = await self._processes.get(process_id)
        links = await self._repo.links(process_id)
        exemptions = await self._repo.exemptions(process_id)
        return MappingFile(
            process=ExportedProcess(bpmn_process_id=process.bpmn_process_id, name=process.name),
            exported_at=self._clock(),
            links=[
                ExportedLink(
                    activity_id=link.activity_id,
                    layer=link.layer,
                    target=link.target,
                    status=link.status,
                    reason=link.reason,
                )
                for link in sorted(links, key=lambda x: (x.activity_id, x.layer, x.target.key))
            ],
            exemptions=[
                ExportedExemption(
                    activity_id=e.activity_id, layer=e.layer, status=e.status, reason=e.reason
                )
                for e in sorted(exemptions, key=lambda x: (x.activity_id, x.layer))
            ],
        )

    async def import_file(self, process_id: str, data: MappingFile) -> ImportResult:
        """Adds or overwrites the file's entries; entries for steps the baseline no longer has are
        skipped and reported."""
        await self._processes.get(process_id)
        entries: list[ExportedLink | ExportedExemption] = [*data.links, *data.exemptions]
        for entry in entries:
            if entry.layer not in MAPPED_LAYERS:
                raise InvalidInput(
                    f"Step {entry.activity_id} uses layer '{entry.layer}', which is not mapped "
                    "per step.",
                    code="LAYER_NOT_MAPPED",
                )
        known = {a.id for a in await self.activities(process_id)}
        skipped = sorted({e.activity_id for e in entries} - known)
        now = self._clock()
        async with self._locks.get(process_id):
            existing = {link.identity: link for link in await self._repo.links(process_id)}
            links = []
            for entry in data.links:
                if entry.activity_id not in known:
                    continue
                identity = link_identity(process_id, entry.activity_id, entry.layer, entry.target)
                current = existing.get(identity)
                links.append(
                    TraceLink(
                        id=current.id if current else self._new_id(),
                        process_id=process_id,
                        activity_id=entry.activity_id,
                        layer=entry.layer,
                        target=entry.target,
                        status=entry.status,
                        source="import",
                        reason=entry.reason,
                        created_at=current.created_at if current else now,
                        updated_at=now,
                    )
                )
            exemptions = [
                Exemption(
                    process_id=process_id,
                    activity_id=e.activity_id,
                    layer=e.layer,
                    status=e.status,
                    source="import",
                    reason=e.reason,
                    created_at=now,
                    updated_at=now,
                )
                for e in data.exemptions
                if e.activity_id in known
            ]
            await self._repo.apply(
                process_id,
                MappingChanges(upsert_links=tuple(links), upsert_exemptions=tuple(exemptions)),
            )
        return ImportResult(
            links=len(links), exemptions=len(exemptions), skipped_activities=skipped
        )

    # --- helpers ------------------------------------------------------------------------------

    async def _require_activity(self, process_id: str, activity_id: str) -> None:
        if not any(a.id == activity_id for a in await self.activities(process_id)):
            raise NotFound(
                f"The baseline has no task with id '{activity_id}'.",
                code="ACTIVITY_NOT_FOUND",
                details={"activity_id": activity_id},
            )

    async def _require_target(self, process: Process, data: LinkCreate) -> SnapshotRef:
        snapshot = await self._code.snapshot(process.project_id)
        if snapshot is None:
            raise _index_missing()
        found = await self._code.resolve(snapshot.id, [data.target])
        if data.target.key not in found:
            raise InvalidInput(
                f"The code index has no {data.target.kind} '{data.target.ref}'. Pick one from "
                "the suggestions, or re-index if the code changed.",
                code="TARGET_NOT_FOUND",
            )
        return snapshot

    async def _link(self, process_id: str, link_id: str) -> TraceLink:
        link = next((x for x in await self._repo.links(process_id) if x.id == link_id), None)
        if link is None:
            raise NotFound(
                f"Link {link_id} does not exist. It may have been removed; reload the mapping.",
                code="LINK_NOT_FOUND",
            )
        return link

    async def _find_identity(self, process_id: str, identity: str) -> TraceLink | None:
        return next((x for x in await self._repo.links(process_id) if x.identity == identity), None)

    async def _link_view(self, link: TraceLink, snapshot: SnapshotRef | None) -> LinkView:
        locations = await self._code.resolve(snapshot.id, [link.target]) if snapshot else {}
        return link_view(link, locations, snapshot is not None)


def _index_missing() -> Conflict:
    return Conflict(
        "This project has not been indexed yet. Index it first so links can be checked against "
        "the code.",
        code="INDEX_MISSING",
    )
