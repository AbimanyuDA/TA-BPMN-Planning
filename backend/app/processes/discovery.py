import os
from pathlib import Path

from app.bpmn.parser import MAX_BYTES, BpmnParseError, parse_bpmn
from app.processes.levels import detect_level
from app.processes.models import BpmnFile, BpmnProcessInfo

SKIPPED_DIRS = frozenset(
    {".git", "node_modules", ".next", "dist", "build", "vendor", "coverage", ".venv", "__pycache__"}
)
MAX_FILES = 200


def find_bpmn_files(root: Path) -> list[BpmnFile]:
    """Every .bpmn file under `root`, skipping dependency and build folders, sorted by path."""
    found: list[BpmnFile] = []
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS and not d.startswith("."))
        for file_name in sorted(files):
            path = Path(directory) / file_name
            # Only regular files that live in the project: a symlinked .bpmn could point at
            # /dev/zero or a FIFO and hang or exhaust the worker.
            if file_name.lower().endswith(".bpmn") and not path.is_symlink() and path.is_file():
                found.append(_describe(root, path))
                if len(found) >= MAX_FILES:
                    return found
    return found


def _describe(root: Path, path: Path) -> BpmnFile:
    relative = path.relative_to(root).as_posix()
    try:
        data = _read_bounded(path)
        if data is None:
            return BpmnFile(path=relative, processes=[], error="File is larger than 5 MB.")
        document = parse_bpmn(data)
    except BpmnParseError as exc:
        return BpmnFile(path=relative, processes=[], error=exc.message)
    except OSError as exc:
        return BpmnFile(
            path=relative, processes=[], error=f"Could not read the file: {exc.strerror}"
        )
    processes = [
        BpmnProcessInfo(id=p.id, name=p.display_name, level=detect_level(relative, p.id))
        for p in document.processes
    ]
    return BpmnFile(path=relative, processes=processes)


def _read_bounded(path: Path) -> bytes | None:
    """The file's bytes, or None when it is larger than the BPMN limit (read stops there)."""
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    return None if len(data) > MAX_BYTES else data


def read_project_file(root: Path, relative: str) -> bytes:
    """Reads a file by its path relative to the project root, refusing anything outside it."""
    try:
        target = (root / relative).resolve()
    except (ValueError, OSError) as exc:
        raise BpmnParseError(
            f"'{relative[:160]}' is not a usable path.", code="PATH_NOT_USABLE"
        ) from exc
    if not target.is_relative_to(root.resolve()):
        raise BpmnParseError(
            f"'{relative}' is outside the project folder.", code="PATH_OUTSIDE_PROJECT"
        )
    if target.exists() and not target.is_file():
        raise BpmnParseError(f"'{relative}' is not a regular file.", code="FILE_NOT_READABLE")
    try:
        data = _read_bounded(target)
    except FileNotFoundError as exc:
        raise BpmnParseError(
            f"'{relative}' does not exist in the project.", code="FILE_NOT_FOUND"
        ) from exc
    except OSError as exc:
        raise BpmnParseError(
            f"'{relative}' could not be read: {exc.strerror}.", code="FILE_NOT_READABLE"
        ) from exc
    if data is None:
        raise BpmnParseError(f"'{relative}' is larger than 5 MB.", code="BPMN_TOO_LARGE")
    return data
