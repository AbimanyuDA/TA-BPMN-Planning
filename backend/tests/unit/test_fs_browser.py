from pathlib import Path

import pytest

from app.core.errors import Forbidden, InvalidInput, NotFound
from app.fs.browser import list_directories


@pytest.fixture
def home(tmp_path: Path) -> Path:
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "Documents").mkdir()
    projects = tmp_path / "Project"
    projects.mkdir()
    erp = projects / "Simple-ERP"
    erp.mkdir()
    (erp / ".git").mkdir()
    (erp / "frontend").mkdir()
    (erp / "frontend" / "package.json").write_text("{}")
    api = projects / "api"
    api.mkdir()
    (api / "go.mod").write_text("module api")
    (projects / ".hidden").mkdir()
    (projects / "notes.txt").write_text("not a folder")
    return tmp_path


def test_empty_path_lists_home_with_shortcuts(home: Path) -> None:
    listing = list_directories(None, home=home)

    assert listing.path == str(home)
    assert [entry.name for entry in listing.entries] == ["Desktop", "Documents", "Project"]
    assert [(s.name, s.path) for s in listing.shortcuts] == [
        ("Home", str(home)),
        ("Desktop", str(home / "Desktop")),
        ("Documents", str(home / "Documents")),
    ]


def test_lists_only_visible_folders_sorted_case_insensitively(home: Path) -> None:
    listing = list_directories(str(home / "Project"), home=home)

    assert [entry.name for entry in listing.entries] == ["api", "Simple-ERP"]
    assert listing.parent == str(home)


def test_marks_likely_project_roots(home: Path) -> None:
    listing = list_directories(str(home / "Project"), home=home)

    markers = {entry.name: entry.markers for entry in listing.entries}
    assert markers == {"api": ("go.mod",), "Simple-ERP": (".git",)}


def test_root_has_no_parent(home: Path) -> None:
    assert list_directories("/", home=home).parent is None


def test_relative_path_is_rejected(home: Path) -> None:
    with pytest.raises(InvalidInput):
        list_directories("Project", home=home)


def test_missing_folder_is_not_found(home: Path) -> None:
    with pytest.raises(NotFound):
        list_directories(str(home / "missing"), home=home)


def test_file_is_not_a_folder(home: Path) -> None:
    with pytest.raises(InvalidInput):
        list_directories(str(home / "Project" / "notes.txt"), home=home)


def test_unreadable_folder_is_forbidden(home: Path) -> None:
    locked = home / "locked"
    locked.mkdir()
    locked.chmod(0o000)
    try:
        with pytest.raises(Forbidden) as caught:
            list_directories(str(locked), home=home)
        assert caught.value.code == "FOLDER_NOT_READABLE"
    finally:
        locked.chmod(0o755)


def test_dot_dot_is_normalized_before_listing(home: Path) -> None:
    listing = list_directories(f"{home}/Project/api/..", home=home)

    assert listing.path == str(home / "Project")
    assert listing.parent == str(home)


def test_folder_inside_unreadable_parent_is_forbidden(home: Path) -> None:
    locked = home / "locked"
    (locked / "inner").mkdir(parents=True)
    locked.chmod(0o000)
    try:
        with pytest.raises(Forbidden):
            list_directories(str(locked / "inner"), home=home)
    finally:
        locked.chmod(0o755)


def test_absurdly_long_path_is_invalid_input(home: Path) -> None:
    with pytest.raises(InvalidInput):
        list_directories("/" + "a" * 5000, home=home)
