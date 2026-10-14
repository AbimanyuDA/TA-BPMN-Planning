from pathlib import Path

from fastapi import APIRouter, Depends, Query

from app.api.deps import require_local_client
from app.fs.browser import DirectoryListing, list_directories

router = APIRouter(prefix="/fs", tags=["filesystem"], dependencies=[Depends(require_local_client)])


@router.get("/directories", summary="List child folders, for the project folder picker")
def directories(
    path: str | None = Query(default=None, description="Absolute folder path; empty means home"),
) -> DirectoryListing:
    # Plain `def`: FastAPI runs it in a worker thread, so a slow disk does not block the event loop.
    # Browsers cannot reveal absolute paths to a page, so the picker asks the local backend.
    return list_directories(path, home=Path.home())
