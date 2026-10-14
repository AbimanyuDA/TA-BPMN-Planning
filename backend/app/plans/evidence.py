"""The code the planner may cite, gathered before any model runs.

Each excerpt gets an id (E1, E2, ...) that is unique within a run. Models cite these ids and never
quote code themselves, so every quote in a plan is the indexed text at the stated lines.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal, Protocol

from app.diff.changes import Change
from app.graphstore.code import ChunkHit
from app.mapping.models import LinkView
from app.plans.context import TaskRef
from app.plans.models import Evidence

MAX_QUOTE_LINES = 40
_RANK = {"baseline": 0, "suggested": 1, "graph": 2, "search": 3, "exemplar": 4}
MAX_LINK_EVIDENCE = 12
EXEMPLARS_PER_ITEM = 2


class CodeReader(Protocol):
    async def lines(
        self, snapshot_id: str, path: str, start: int, end: int
    ) -> list[tuple[int, str]]: ...

    async def search(
        self, snapshot_id: str, query: str, layer: str, limit: int
    ) -> list[ChunkHit]: ...

    async def tables(self, snapshot_id: str, places: list[tuple[str, int]]) -> list[ChunkHit]: ...


@dataclass(frozen=True)
class Inventory:
    """What exists in the snapshot: the validator's ground truth."""

    files: dict[str, str]  # path -> layer
    symbols: frozenset[str]  # path::name

    def has_file(self, path: str) -> bool:
        return path in self.files

    def has_symbol(self, path: str, name: str) -> bool:
        return f"{path}::{name}" in self.symbols

    def folders(self, layer: str, limit: int = 6) -> list[str]:
        """The folders that hold most of a layer's files: where new files of that layer go."""
        counts = Counter(
            str(PurePosixPath(p).parent) for p, lay in self.files.items() if lay == layer
        )
        return [folder for folder, _ in counts.most_common(limit)]

    def latest_files(self, folder: str, limit: int = 3) -> list[str]:
        """The last few file names in a folder, in name order: shows how new files are named
        (for example the next migration number)."""
        names = sorted(
            PurePosixPath(p).name for p in self.files if str(PurePosixPath(p).parent) == folder
        )
        return names[-limit:]

    def layer_folders(self, layer: str) -> set[str]:
        """Every folder that holds a file of this layer."""
        return {str(PurePosixPath(p).parent) for p, lay in self.files.items() if lay == layer}

    def layer_extensions(self, layer: str) -> set[str]:
        """File types this layer is written in, such as .go and .sql for db."""
        return {PurePosixPath(p).suffix.lower() for p, lay in self.files.items() if lay == layer}

    def folder_used(self, folder: str) -> bool:
        return any(str(PurePosixPath(p).parent) == folder for p in self.files)


@dataclass
class EvidenceBook:
    """Hands out ids and remembers every excerpt of a run."""

    items: dict[str, Evidence] = field(default_factory=dict)
    _by_place: dict[tuple[str, int], str] = field(default_factory=dict)

    def add(self, evidence: Evidence) -> Evidence:
        place = (evidence.path, evidence.start_line)
        if place in self._by_place:
            known = self.items[self._by_place[place]]
            if _RANK[evidence.kind] < _RANK[known.kind]:
                # The same excerpt reached again through a stronger route (a confirmed link
                # where an exemplar was) keeps its id but takes the stronger kind.
                known = known.model_copy(update={"kind": evidence.kind})
                self.items[known.id] = known
            return known
        numbered = evidence.model_copy(update={"id": f"E{len(self.items) + 1}"})
        self.items[numbered.id] = numbered
        self._by_place[place] = numbered.id
        return numbered

    def get(self, evidence_id: str) -> Evidence | None:
        return self.items.get(evidence_id.strip().upper())

    def at(self, path: str, start_line: int) -> Evidence | None:
        """The excerpt that starts at this place, if this run has it."""
        evidence_id = self._by_place.get((path, start_line))
        return self.items[evidence_id] if evidence_id else None


@dataclass(frozen=True)
class ChangeContext:
    change: Change
    tasks: tuple[TaskRef, ...]
    evidence: tuple[Evidence, ...]  # links of the affected tasks first, then exemplars


async def gather(
    change: Change,
    tasks: Sequence[TaskRef],
    links: Sequence[LinkView],
    reader: CodeReader,
    snapshot_id: str,
    book: EvidenceBook,
) -> ChangeContext:
    found: list[Evidence] = []
    for link in links[:MAX_LINK_EVIDENCE]:
        if link.location is None:
            continue
        loc = link.location
        quote = await _quote(reader, snapshot_id, loc.path, loc.start_line, loc.end_line)
        if not quote:
            continue
        found.append(
            book.add(
                Evidence(
                    id="",
                    path=loc.path,
                    start_line=loc.start_line,
                    end_line=min(loc.end_line, loc.start_line + MAX_QUOTE_LINES - 1),
                    quote=quote,
                    kind="baseline" if link.status == "confirmed" else "suggested",
                    symbol=loc.symbol,
                    layer=str(link.layer),
                )
            )
        )

    # The tables the linked code reads or writes, with every migration that shapes them: a new
    # status or column has to fit the constraints already there.
    places = [(link.location.path, link.location.start_line) for link in links if link.location]
    for hit in await reader.tables(snapshot_id, places):
        found.append(book.add(_from_hit(hit, "graph")))

    covered = {e.layer for e in found}
    names = " ".join(t.name for t in tasks)
    for item in change.checklist:
        limit = 1 if item.layer in covered else EXEMPLARS_PER_ITEM
        for hit in await reader.search(snapshot_id, f"{names} {item.text}", item.layer, limit):
            found.append(book.add(_from_hit(hit, "exemplar")))
    unique = list({e.id: e for e in found}.values())
    return ChangeContext(change, tuple(tasks), tuple(unique))


async def reread(
    evidence: Evidence, reader: CodeReader, snapshot_id: str, book: EvidenceBook
) -> Evidence | None:
    """An excerpt from an earlier run, read again from the current index and numbered in this
    run's book. None when those lines are no longer there."""
    quote = await _quote(reader, snapshot_id, evidence.path, evidence.start_line, evidence.end_line)
    if not quote:
        return None
    return book.add(evidence.model_copy(update={"id": "", "quote": quote}))


async def _quote(reader: CodeReader, snapshot_id: str, path: str, start: int, end: int) -> str:
    lines = await reader.lines(snapshot_id, path, start, min(end, start + MAX_QUOTE_LINES - 1))
    return "\n".join(text for _, text in lines)


def _from_hit(hit: ChunkHit, kind: Literal["graph", "exemplar"]) -> Evidence:
    return Evidence(
        id="",
        path=hit.path,
        start_line=hit.start_line,
        end_line=min(hit.end_line, hit.start_line + MAX_QUOTE_LINES - 1),
        quote="\n".join(hit.text.splitlines()[:MAX_QUOTE_LINES]),
        kind=kind,
        symbol=hit.symbol,
        layer=hit.layer,
    )
