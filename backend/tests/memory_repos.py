from datetime import datetime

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
