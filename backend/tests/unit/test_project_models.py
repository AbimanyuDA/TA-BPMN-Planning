import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.errors import InvalidInput
from app.projects.models import LayerRule, ProjectCreate, ProjectUpdate
from app.projects.paths import resolve_project_root


def test_name_is_trimmed() -> None:
    assert ProjectCreate(name="  Simple ERP  ", root_path="/tmp").name == "Simple ERP"


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_name_length_is_enforced(name: str) -> None:
    with pytest.raises(ValidationError):
        ProjectCreate(name=name, root_path="/tmp")


def test_layer_rule_accepts_relative_glob() -> None:
    rule = LayerRule(glob="backend/internal/*/usecase/**", layer="usecase")
    assert rule.layer == "usecase"


@pytest.mark.parametrize("glob", ["", "/etc/**", "../outside/**", "src/../../x"])
def test_layer_rule_rejects_unsafe_globs(glob: str) -> None:
    with pytest.raises(ValidationError):
        LayerRule(glob=glob, layer="ui")


def test_layer_rule_rejects_unknown_layer() -> None:
    with pytest.raises(ValidationError):
        LayerRule(glob="src/**", layer="frontend")  # type: ignore[arg-type]


def test_update_needs_at_least_one_field() -> None:
    with pytest.raises(ValidationError):
        ProjectUpdate()


def test_resolve_project_root_returns_resolved_directory(tmp_path: Path) -> None:
    target = tmp_path / "repo"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)

    assert resolve_project_root(str(link)) == target.resolve()


def test_resolve_project_root_requires_absolute_path() -> None:
    with pytest.raises(InvalidInput) as caught:
        resolve_project_root("relative/path")
    assert caught.value.code == "PATH_NOT_ABSOLUTE"


def test_resolve_project_root_reports_missing_folder(tmp_path: Path) -> None:
    with pytest.raises(InvalidInput) as caught:
        resolve_project_root(str(tmp_path / "missing"))
    assert caught.value.code == "FOLDER_NOT_FOUND"


def test_resolve_project_root_rejects_files(tmp_path: Path) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x")
    with pytest.raises(InvalidInput) as caught:
        resolve_project_root(str(file))
    assert caught.value.code == "NOT_A_FOLDER"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any folder")
def test_resolve_project_root_rejects_unreadable_folder(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o000)
    try:
        with pytest.raises(InvalidInput) as caught:
            resolve_project_root(str(locked))
        assert caught.value.code == "FOLDER_NOT_READABLE"
    finally:
        locked.chmod(0o755)


def test_resolve_project_root_normalizes_dot_dot(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()

    assert resolve_project_root(f"{tmp_path}/repo/sub/..") == (tmp_path / "repo").resolve()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any folder")
def test_folder_inside_unreadable_parent_is_not_readable(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    (locked / "inner").mkdir(parents=True)
    locked.chmod(0o000)
    try:
        with pytest.raises(InvalidInput) as caught:
            resolve_project_root(str(locked / "inner"))
        assert caught.value.code == "FOLDER_NOT_READABLE"
    finally:
        locked.chmod(0o755)


def test_absurdly_long_path_is_rejected_cleanly() -> None:
    with pytest.raises(InvalidInput) as caught:
        resolve_project_root("/" + "a" * 5000)
    assert caught.value.code == "PATH_NOT_USABLE"
