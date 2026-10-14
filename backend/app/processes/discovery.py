import os
from pathlib import Path

from app.bpmn.parser import MAX_BYTES, BpmnParseError, parse_bpmn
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
            if file_name.lower().endswith(".bpmn"):
                found.append(_describe(root, Path(directory) / file_name))
                if len(found) >= MAX_FILES:
                    return found
    return found


def _describe(root: Path, path: Path) -> BpmnFile:
    relative = path.relative_to(root).as_posix()
    try:
        if path.stat().st_size > MAX_BYTES:
            return BpmnFile(path=relative, processes=[], error="File is larger than 5 MB.")
        document = parse_bpmn(path.read_bytes())
    except BpmnParseError as exc:
        return BpmnFile(path=relative, processes=[], error=exc.message)
    except OSError as exc:
        return BpmnFile(
            path=relative, processes=[], error=f"Could not read the file: {exc.strerror}"
        )
    processes = [BpmnProcessInfo(id=p.id, name=p.display_name) for p in document.processes]
    return BpmnFile(path=relative, processes=processes)


def read_project_file(root: Path, relative: str) -> bytes:
    """Reads a file by its path relative to the project root, refusing anything outside it."""
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise BpmnParseError(
            f"'{relative}' is outside the project folder.", code="PATH_OUTSIDE_PROJECT"
        )
    try:
        return target.read_bytes()
    except FileNotFoundError as exc:
        raise BpmnParseError(
            f"'{relative}' does not exist in the project.", code="FILE_NOT_FOUND"
        ) from exc
    except OSError as exc:
        raise BpmnParseError(
            f"'{relative}' could not be read: {exc.strerror}.", code="FILE_NOT_READABLE"
        ) from exc
