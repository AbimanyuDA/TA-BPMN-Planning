from datetime import datetime
from typing import Protocol

from app.projects.models import LayerRule, Project


class ProjectRepository(Protocol):
    async def add(self, project: Project) -> None: ...

    async def list_all(self) -> list[Project]: ...

    async def get(self, project_id: str) -> Project | None: ...

    async def find_by_root(self, root_path: str) -> Project | None: ...

    async def update(
        self,
        project_id: str,
        *,
        name: str | None,
        layer_rules: list[LayerRule] | None,
        updated_at: datetime,
    ) -> Project | None: ...

    async def delete(self, project_id: str) -> bool: ...
