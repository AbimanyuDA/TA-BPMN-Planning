from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from app.core.errors import Conflict, NotFound
from app.projects.models import Project, ProjectCreate, ProjectUpdate
from app.projects.paths import resolve_project_root
from app.projects.repository import ProjectRepository


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return uuid4().hex


class ProjectService:
    def __init__(
        self,
        repo: ProjectRepository,
        *,
        clock: Callable[[], datetime] = _utc_now,
        new_id: Callable[[], str] = _new_id,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._new_id = new_id

    async def create(self, data: ProjectCreate) -> Project:
        root = str(resolve_project_root(data.root_path))
        existing = await self._repo.find_by_root(root)
        if existing is not None:
            raise _already_registered(existing)

        now = self._clock()
        project = Project(
            id=self._new_id(),
            name=data.name,
            root_path=root,
            layer_rules=data.layer_rules,
            created_at=now,
            updated_at=now,
        )
        await self._repo.add(project)
        return project

    async def list_all(self) -> list[Project]:
        return await self._repo.list_all()

    async def get(self, project_id: str) -> Project:
        project = await self._repo.get(project_id)
        if project is None:
            raise _not_found(project_id)
        return project

    async def update(self, project_id: str, data: ProjectUpdate) -> Project:
        project = await self._repo.update(
            project_id,
            name=data.name,
            layer_rules=data.layer_rules,
            updated_at=self._clock(),
        )
        if project is None:
            raise _not_found(project_id)
        return project

    async def delete(self, project_id: str) -> None:
        if not await self._repo.delete(project_id):
            raise _not_found(project_id)


def _not_found(project_id: str) -> NotFound:
    return NotFound(
        f"Project {project_id} does not exist. It may have been deleted; reload the project list.",
        code="PROJECT_NOT_FOUND",
        details={"project_id": project_id},
    )


def _already_registered(existing: Project) -> Conflict:
    return Conflict(
        f"This folder is already registered as project '{existing.name}'. "
        "Open that project instead.",
        code="PROJECT_EXISTS",
        details={"project_id": existing.id},
    )
