"""Browsing the indexed code: the file tree and a file's text, both from the index.

Only files the index holds can be read, and their text is rebuilt from the index's chunks, where
secrets are already redacted; nothing is read from disk here."""

from typing import Protocol

from pydantic import BaseModel

from app.core.errors import NotFound
from app.graphstore.code import SnapshotInfo

MAX_LINES = 5000


class IndexedFile(BaseModel):
    path: str
    layer: str


class FileTree(BaseModel):
    snapshot_id: str | None
    files: list[IndexedFile]


class FileText(BaseModel):
    path: str
    layer: str
    lines: list[tuple[int, str]]
    truncated: bool


class CodeIndex(Protocol):
    async def current(self, project_id: str) -> SnapshotInfo | None: ...

    async def inventory(self, snapshot_id: str) -> tuple[dict[str, str], set[str]]: ...

    async def lines(
        self, snapshot_id: str, path: str, start: int, end: int
    ) -> list[tuple[int, str]]: ...


class CodeBrowser:
    def __init__(self, code: CodeIndex) -> None:
        self._code = code

    async def tree(self, project_id: str) -> FileTree:
        snapshot = await self._code.current(project_id)
        if snapshot is None:
            return FileTree(snapshot_id=None, files=[])
        files, _ = await self._code.inventory(snapshot.id)
        return FileTree(
            snapshot_id=snapshot.id,
            files=[IndexedFile(path=p, layer=layer) for p, layer in sorted(files.items())],
        )

    async def text(self, project_id: str, path: str) -> FileText:
        snapshot = await self._code.current(project_id)
        files, _ = await self._code.inventory(snapshot.id) if snapshot else ({}, set())
        if snapshot is None or path not in files:
            raise NotFound(f"'{path[:200]}' is not in the code index.", code="FILE_NOT_INDEXED")
        lines = await self._code.lines(snapshot.id, path, 1, MAX_LINES + 1)
        return FileText(
            path=path,
            layer=files[path],
            lines=lines[:MAX_LINES],
            truncated=len(lines) > MAX_LINES,
        )
