from datetime import datetime
from typing import Any

from app.projects.models import LayerRule, Project


class InMemoryProjectRepository:
    def __init__(self) -> None:
        self._items: dict[str, Project] = {}

    async def add(self, project: Project) -> None:
        self._items[project.id] = project

    async def list_all(self) -> list[Project]:
        return sorted(self._items.values(), key=lambda p: p.created_at, reverse=True)

    async def get(self, project_id: str) -> Project | None:
        return self._items.get(project_id)

    async def find_by_root(self, root_path: str) -> Project | None:
        return next((p for p in self._items.values() if p.root_path == root_path), None)

    async def update(
        self,
        project_id: str,
        *,
        name: str | None,
        layer_rules: list[LayerRule] | None,
        updated_at: datetime,
    ) -> Project | None:
        current = self._items.get(project_id)
        if current is None:
            return None
        changes: dict[str, object] = {"updated_at": updated_at}
        if name is not None:
            changes["name"] = name
        if layer_rules is not None:
            changes["layer_rules"] = layer_rules
        updated = current.model_copy(update=changes)
        self._items[project_id] = updated
        return updated

    async def delete(self, project_id: str) -> bool:
        return self._items.pop(project_id, None) is not None


class InMemoryMappingRepository:
    def __init__(self) -> None:
        from app.mapping.models import Exemption, TraceLink

        self.links_by_id: dict[str, TraceLink] = {}
        self.exemptions_by_identity: dict[str, Exemption] = {}
        self.applied = 0

    async def links(self, process_id: str) -> list[Any]:
        return [x for x in self.links_by_id.values() if x.process_id == process_id]

    async def exemptions(self, process_id: str) -> list[Any]:
        return [x for x in self.exemptions_by_identity.values() if x.process_id == process_id]

    async def apply(self, process_id: str, changes: Any) -> None:
        self.applied += 1
        for link_id in changes.delete_links:
            self.links_by_id.pop(link_id, None)
        for identity in changes.delete_exemptions:
            self.exemptions_by_identity.pop(identity, None)
        for link in changes.upsert_links:
            clash = [x for x in self.links_by_id.values() if x.identity == link.identity]
            assert all(x.id == link.id for x in clash), "identity must stay unique"
            self.links_by_id[link.id] = link
        for exemption in changes.upsert_exemptions:
            self.exemptions_by_identity[exemption.identity] = exemption


class FakeCodeLookup:
    """A code index with a fixed set of targets, each at a made-up location."""

    def __init__(self, targets: dict[str, str] | None = None, snapshot: str | None = "snap-1"):
        from app.mapping.models import Location

        self.snapshot_id = snapshot
        # target key -> layer
        self.targets = dict(targets or {})
        self._location = Location

    async def snapshot(self, project_id: str) -> Any:
        from app.mapping.view import SnapshotRef

        return SnapshotRef(self.snapshot_id, None) if self.snapshot_id else None

    async def resolve(self, snapshot_id: str, targets: Any) -> dict[str, Any]:
        return {
            t.key: self._location(
                path=t.ref.split("::")[0], start_line=1, end_line=9, layer=self.targets[t.key]
            )
            for t in targets
            if t.key in self.targets
        }

    async def options(self, snapshot_id: str, query: str, layer: str | None, limit: int) -> Any:
        from app.mapping.models import Target, TargetOption

        found = []
        for key, target_layer in self.targets.items():
            kind, _, ref = key.partition(":")
            if query.lower() in ref.lower() and layer in (None, target_layer):
                target = Target(kind=kind, ref=ref)  # type: ignore[arg-type]
                found.append(
                    TargetOption(
                        target=target,
                        layer=target_layer,
                        location=self._location(path=ref, start_line=1, end_line=9),
                    )
                )
        return found[:limit]


class StubProcesses:
    """Serves one process whose baseline is the given BPMN."""

    def __init__(self, xml: bytes, process_id: str = "proc-1", project_id: str = "proj-1"):
        from app.bpmn.activity_graph import build_activity_graph
        from app.bpmn.parser import parse_bpmn
        from app.bpmn.relations import classify_relations
        from app.processes.models import Process, ProcessVersion
        from app.processes.service import ProcessGraph

        bpmn_process = parse_bpmn(xml).processes[0]
        self.xml = xml
        now = datetime(2026, 10, 14, 9, 0)
        self.process = Process(
            id=process_id,
            project_id=project_id,
            bpmn_process_id=bpmn_process.id,
            name=bpmn_process.display_name,
            source_path="p2p.bpmn",
            created_at=now,
            baseline=ProcessVersion(
                id="v1", kind="baseline", xml_hash="h", created_at=now, updated_at=now
            ),
        )
        self.process_graph = ProcessGraph(
            build_activity_graph(bpmn_process), tuple(classify_relations(bpmn_process)), ()
        )

    async def get(self, process_id: str) -> Any:
        from app.core.errors import NotFound

        if process_id != self.process.id:
            raise NotFound("no such process", code="PROCESS_NOT_FOUND")
        return self.process

    async def graph(self, process_id: str, kind: str) -> Any:
        await self.get(process_id)
        return self.process_graph
