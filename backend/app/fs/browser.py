from dataclasses import dataclass
from pathlib import Path

from app.core.errors import Forbidden, InvalidInput, NotFound
from app.core.paths import normalized_absolute, shown

# Files whose presence suggests "this folder is a project root". Order is the display order.
PROJECT_MARKERS = (
    ".git",
    "package.json",
    "go.mod",
    "pyproject.toml",
    "composer.json",
    "pom.xml",
    "Cargo.toml",
)
SHORTCUT_NAMES = ("Desktop", "Documents", "Downloads")
MAX_ENTRIES = 2000


@dataclass(frozen=True)
class DirectoryEntry:
    name: str
    path: str
    markers: tuple[str, ...]


@dataclass(frozen=True)
class Shortcut:
    name: str
    path: str


@dataclass(frozen=True)
class DirectoryListing:
    path: str
    parent: str | None
    entries: tuple[DirectoryEntry, ...]
    shortcuts: tuple[Shortcut, ...]
    truncated: bool


def list_directories(raw_path: str | None, *, home: Path) -> DirectoryListing:
    folder = _open_folder(raw_path, home)
    try:
        children = sorted(
            (child for child in folder.iterdir() if _is_visible_folder(child)),
            key=lambda child: child.name.casefold(),
        )
    except PermissionError as exc:
        raise _not_readable(folder) from exc
    except OSError as exc:
        raise _unusable(str(folder), exc) from exc

    entries = tuple(
        DirectoryEntry(name=child.name, path=str(child), markers=_markers(child))
        for child in children[:MAX_ENTRIES]
    )
    parent = None if folder.parent == folder else str(folder.parent)
    return DirectoryListing(
        path=str(folder),
        parent=parent,
        entries=entries,
        shortcuts=_shortcuts(home),
        truncated=len(children) > MAX_ENTRIES,
    )


def _open_folder(raw_path: str | None, home: Path) -> Path:
    if not raw_path:
        return home
    path = normalized_absolute(raw_path)
    if path is None:
        raise InvalidInput(
            f"'{shown(raw_path)}' is not an absolute path.", code="PATH_NOT_ABSOLUTE"
        )
    try:
        if not path.exists():
            raise NotFound(f"No folder exists at {shown(raw_path)}.", code="FOLDER_NOT_FOUND")
        if not path.is_dir():
            raise InvalidInput(f"{shown(raw_path)} is a file, not a folder.", code="NOT_A_FOLDER")
    except PermissionError as exc:
        raise _not_readable(path) from exc
    except OSError as exc:
        raise _unusable(raw_path, exc) from exc
    return path


def _is_visible_folder(path: Path) -> bool:
    if path.name.startswith("."):
        return False
    try:
        return path.is_dir()
    except OSError:
        return False


def _markers(folder: Path) -> tuple[str, ...]:
    try:
        return tuple(marker for marker in PROJECT_MARKERS if (folder / marker).exists())
    except OSError:
        return ()


def _shortcuts(home: Path) -> tuple[Shortcut, ...]:
    named = [Shortcut("Home", str(home))]
    named += [Shortcut(name, str(home / name)) for name in SHORTCUT_NAMES if (home / name).is_dir()]
    return tuple(named)


def _not_readable(folder: Path) -> Forbidden:
    hint = (
        " On macOS, allow your terminal to access this folder in System Settings → Privacy & "
        "Security → Files and Folders."
    )
    return Forbidden(f"The backend cannot read {folder}.{hint}", code="FOLDER_NOT_READABLE")


def _unusable(raw_path: str, exc: OSError) -> InvalidInput:
    return InvalidInput(
        f"{shown(raw_path)} cannot be opened: {exc.strerror or exc}.", code="PATH_NOT_USABLE"
    )
