import os
from pathlib import Path

from app.core.errors import InvalidInput
from app.core.paths import normalized_absolute, shown


def resolve_project_root(raw: str) -> Path:
    path = normalized_absolute(raw)
    if path is None:
        raise InvalidInput(
            f"'{shown(raw)}' is not an absolute path. Pick the folder with Browse or paste its "
            "full path.",
            code="PATH_NOT_ABSOLUTE",
        )
    try:
        if not path.exists():
            raise InvalidInput(f"No folder exists at {shown(raw)}.", code="FOLDER_NOT_FOUND")
        resolved = path.resolve(strict=True)
        if not resolved.is_dir():
            raise InvalidInput(
                f"{shown(raw)} is a file. Choose the project's folder.", code="NOT_A_FOLDER"
            )
    except PermissionError as exc:
        raise _not_readable(shown(raw)) from exc
    except OSError as exc:
        raise InvalidInput(
            f"{shown(raw)} cannot be used: {exc.strerror or exc}.", code="PATH_NOT_USABLE"
        ) from exc

    if not os.access(resolved, os.R_OK | os.X_OK):
        raise _not_readable(str(resolved))
    if _too_broad(resolved):
        # Indexing a whole disk or home folder would read other projects, mail, keys and
        # documents the user never meant to hand over.
        raise InvalidInput(
            f"{resolved} holds far more than one project. Pick the project's own folder.",
            code="FOLDER_TOO_BROAD",
        )
    return resolved


def _too_broad(path: Path) -> bool:
    home = Path.home().resolve()
    return path == Path(path.anchor) or path == home or path in home.parents


def is_same_folder(a: str, b: str) -> bool:
    """True when both paths point at one folder, e.g. differing only in letter case on macOS."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _not_readable(path: str) -> InvalidInput:
    return InvalidInput(
        f"The backend cannot read {path}. Check the folder's permissions.",
        code="FOLDER_NOT_READABLE",
    )
