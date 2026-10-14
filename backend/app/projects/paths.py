import os
from pathlib import Path

from app.core.errors import InvalidInput


def resolve_project_root(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        raise InvalidInput(
            f"'{raw}' is not an absolute path. Pick the folder with Browse or paste its full path.",
            code="PATH_NOT_ABSOLUTE",
        )
    if not path.exists():
        raise InvalidInput(f"No folder exists at {raw}.", code="FOLDER_NOT_FOUND")

    resolved = path.resolve()
    if not resolved.is_dir():
        raise InvalidInput(f"{raw} is a file. Choose the project's folder.", code="NOT_A_FOLDER")
    if not os.access(resolved, os.R_OK | os.X_OK):
        raise InvalidInput(
            f"The backend cannot read {resolved}. Check the folder's permissions.",
            code="FOLDER_NOT_READABLE",
        )
    return resolved
