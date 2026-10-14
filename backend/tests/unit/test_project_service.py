from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.errors import Conflict, InvalidInput, NotFound
from app.projects.models import LayerRule, ProjectCreate, ProjectUpdate
from app.projects.paths import resolve_project_root
from app.projects.service import ProjectService
from tests.memory_repos import InMemoryProjectRepository

NOW = datetime(2026, 10, 14, 9, 0, tzinfo=UTC)


def make_service(repo: InMemoryProjectRepository | None = None) -> ProjectService:
    ids = iter(f"p{n}" for n in range(1, 100))
    return ProjectService(
        repo or InMemoryProjectRepository(),
        clock=lambda: NOW,
        new_id=lambda: next(ids),
    )


async def test_create_stores_resolved_root(tmp_path: Path) -> None:
    service = make_service()

    project = await service.create(ProjectCreate(name="ERP", root_path=str(tmp_path)))

    assert project.id == "p1"
    assert project.root_path == str(tmp_path.resolve())
    assert project.created_at == NOW
    assert await service.list_all() == [project]


async def test_same_folder_twice_is_a_conflict_pointing_at_the_existing_project(
    tmp_path: Path,
) -> None:
    service = make_service()
    first = await service.create(ProjectCreate(name="ERP", root_path=str(tmp_path)))

    with pytest.raises(Conflict) as caught:
        await service.create(ProjectCreate(name="Again", root_path=str(tmp_path)))

    assert caught.value.code == "PROJECT_EXISTS"
    assert caught.value.details == {"project_id": first.id}


async def test_update_changes_only_given_fields(tmp_path: Path) -> None:
    service = make_service()
    created = await service.create(ProjectCreate(name="ERP", root_path=str(tmp_path)))
    rules = [LayerRule(glob="web/**", layer="ui")]

    renamed = await service.update(created.id, ProjectUpdate(name="Mini ERP"))
    ruled = await service.update(created.id, ProjectUpdate(layer_rules=rules))

    assert renamed.name == "Mini ERP"
    assert renamed.layer_rules == []
    assert ruled.name == "Mini ERP"
    assert ruled.layer_rules == rules


async def test_get_update_delete_missing_project_raise_not_found() -> None:
    service = make_service()

    with pytest.raises(NotFound):
        await service.get("nope")
    with pytest.raises(NotFound):
        await service.update("nope", ProjectUpdate(name="x"))
    with pytest.raises(NotFound):
        await service.delete("nope")


async def test_delete_removes_project_but_not_folder(tmp_path: Path) -> None:
    service = make_service()
    created = await service.create(ProjectCreate(name="ERP", root_path=str(tmp_path)))

    await service.delete(created.id)

    assert await service.list_all() == []
    assert tmp_path.is_dir()


async def test_same_folder_with_different_letter_case_is_a_conflict(tmp_path: Path) -> None:
    repo = tmp_path / "Repo"
    repo.mkdir()
    other_case = tmp_path / "repo"
    if not other_case.exists():
        pytest.skip("filesystem is case-sensitive")
    service = make_service()
    await service.create(ProjectCreate(name="ERP", root_path=str(repo)))

    with pytest.raises(Conflict):
        await service.create(ProjectCreate(name="Again", root_path=str(other_case)))


@pytest.mark.parametrize("root", ["/", str(Path.home())])
def test_whole_disk_or_home_folder_is_refused(root: str) -> None:
    with pytest.raises(InvalidInput, match="far more than one project"):
        resolve_project_root(root)
