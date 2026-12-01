from pathlib import Path

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.deps import require_local_client
from app.fs.browser import DirectoryListing, list_directories
from app.processes.discovery import find_bpmn_files
from app.processes.models import BpmnFile
from app.projects.paths import resolve_project_root

router = APIRouter(prefix="/fs", tags=["filesystem"], dependencies=[Depends(require_local_client)])


class FolderBpmnFiles(BaseModel):
    items: list[BpmnFile]


@router.get("/directories", summary="List child folders, for the project folder picker")
def directories(
    path: str | None = Query(default=None, description="Absolute folder path; empty means home"),
) -> DirectoryListing:
    # Plain `def`: FastAPI runs it in a worker thread, so a slow disk does not block the event loop.
    # Browsers cannot reveal absolute paths to a page, so the picker asks the local backend.
    return list_directories(path, home=Path.home())


@router.get(
    "/bpmn-files",
    summary="BPMN files in a folder that is about to become a project",
)
def folder_bpmn_files(
    path: str = Query(description="Absolute path of the project folder"),
) -> FolderBpmnFiles:
    # The folder passes the same checks as creating the project, so the scan never walks a home
    # folder or a whole disk. Plain `def` for the same reason as above.
    return FolderBpmnFiles(items=find_bpmn_files(resolve_project_root(path)))
