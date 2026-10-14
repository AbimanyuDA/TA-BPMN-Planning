"""The code index in Neo4j: one Snapshot per indexing run, holding File, Symbol and Chunk nodes
and the links between layers. A new snapshot replaces the previous one only once it is complete.
"""

import json
import logging
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, LiteralString

from neo4j import AsyncManagedTransaction

from app.core.errors import NotFound
from app.graphstore.driver import GraphStore

logger = logging.getLogger(__name__)
BATCH = 500
VECTOR_INDEX = "chunk_embedding"
FULLTEXT_INDEX = "chunk_text"
VECTOR_PROPERTIES = ("embedding", "snapshot_id", "layer")
MAX_FETCH = 20_000


@dataclass(frozen=True)
class SnapshotInfo:
    id: str
    project_id: str
    status: str
    created_at: datetime
    finished_at: datetime | None
    embedding_model: str
    stats: dict[str, Any]


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: str
    symbol_id: str
    path: str
    symbol: str
    kind: str
    layer: str
    start_line: int
    end_line: int
    text: str
    score: float


class Neo4jCodeRepository:
    def __init__(self, graph: GraphStore, *, fetch_factor: int = 20) -> None:
        self._graph = graph
        self._fetch_factor = fetch_factor

    # --- schema ---------------------------------------------------------------------------

    async def ensure_indexes(self, dimension: int) -> None:
        """The vector index needs the embedding size, and carries snapshot and layer as filter
        properties so a search is limited to one project inside the index. An index built for
        another model or without those filters is rebuilt."""
        result = await self._graph.read(
            "SHOW INDEXES YIELD name, properties, options WHERE name = $name "
            "RETURN properties, options",
            name=VECTOR_INDEX,
        )
        if result.records:
            record = result.records[0]
            config = (record["options"] or {}).get("indexConfig", {})
            if config.get("vector.dimensions") != dimension or list(
                record["properties"] or []
            ) != list(VECTOR_PROPERTIES):
                logger.warning("Rebuilding the vector index (%s dimensions, filtered)", dimension)
                await self._graph.write("DROP INDEX chunk_embedding IF EXISTS")
        await self._graph.write(
            "CYPHER 25 CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS FOR (c:Chunk) "
            "ON c.embedding WITH [c.snapshot_id, c.layer] "
            "OPTIONS {indexConfig: {`vector.dimensions`: $dimension, "
            "`vector.similarity_function`: 'cosine'}}",
            dimension=dimension,
        )
        await self._graph.write(
            "CREATE FULLTEXT INDEX chunk_text IF NOT EXISTS FOR (c:Chunk) "
            "ON EACH [c.search_text, c.symbol_name]"
        )
        for statement in _LOOKUP_INDEXES:
            await self._graph.write(statement)
        await self._graph.write("CALL db.awaitIndexes(60)")

    # --- snapshots ------------------------------------------------------------------------

    async def start_snapshot(
        self, project_id: str, snapshot_id: str, model: str, at: datetime
    ) -> None:
        result = await self._graph.write(
            """
            MATCH (p:Project {id: $project_id})
            CREATE (p)-[:HAS_SNAPSHOT]->(s:Snapshot {
                id: $id, project_id: $project_id, status: 'building', created_at: $at,
                embedding_model: $model, stats: '{}'
            })
            RETURN s.id AS id
            """,
            project_id=project_id,
            id=snapshot_id,
            model=model,
            at=at,
        )
        if not result.records:
            raise _project_gone()

    async def finish_snapshot(self, snapshot_id: str, stats: dict[str, Any], at: datetime) -> None:
        result = await self._graph.write(
            "MATCH (:Project)-[:HAS_SNAPSHOT]->(s:Snapshot {id: $id}) "
            "SET s.status = 'ready', s.finished_at = $at, s.stats = $stats RETURN s.id AS id",
            id=snapshot_id,
            at=at,
            stats=json.dumps(stats),
        )
        if not result.records:
            raise _project_gone()

    async def fail_snapshot(self, snapshot_id: str) -> None:
        await self.delete_snapshot(snapshot_id)

    async def current(self, project_id: str) -> SnapshotInfo | None:
        result = await self._graph.read(
            """
            MATCH (:Project {id: $project_id})-[:HAS_SNAPSHOT]->(s:Snapshot {status: 'ready'})
            RETURN s ORDER BY s.finished_at DESC LIMIT 1
            """,
            project_id=project_id,
        )
        return _snapshot(result.records[0]["s"]) if result.records else None

    async def replace_older(self, project_id: str, keep: str) -> None:
        result = await self._graph.read(
            "MATCH (:Project {id: $project_id})-[:HAS_SNAPSHOT]->(s:Snapshot) "
            "WHERE s.id <> $keep RETURN s.id AS id",
            project_id=project_id,
            keep=keep,
        )
        for record in result.records:
            await self.delete_snapshot(record["id"])

    async def delete_snapshot(self, snapshot_id: str) -> None:
        # One static label per query so the (label, snapshot_id) indexes are used, and slices
        # so a large index never needs one huge transaction.
        for query in _DELETE_SLICES:
            while True:
                result = await self._graph.write(query, id=snapshot_id)
                if not result.records or result.records[0]["n"] == 0:
                    break
        await self._graph.write("MATCH (s:Snapshot {id: $id}) DETACH DELETE s", id=snapshot_id)

    async def delete_project_index(self, project_id: str) -> None:
        result = await self._graph.read(
            "MATCH (:Project {id: $project_id})-[:HAS_SNAPSHOT]->(s:Snapshot) RETURN s.id AS id",
            project_id=project_id,
        )
        for record in result.records:
            await self.delete_snapshot(record["id"])

    async def known_vectors(
        self, project_id: str, model: str, hashes: Sequence[str]
    ) -> dict[str, list[float]]:
        """Vectors already computed for these chunk texts, so unchanged code is not embedded
        again. Asked in batches, so a large project never loads every vector at once."""
        found: dict[str, list[float]] = {}
        for batch in _batches(hashes, 1000):
            result = await self._graph.read(
                """
                MATCH (:Project {id: $project_id})-[:HAS_SNAPSHOT]->(s:Snapshot)
                WHERE s.status = 'ready' AND s.embedding_model = $model
                MATCH (c:Chunk {snapshot_id: s.id})
                WHERE c.text_hash IN $hashes AND c.embedding IS NOT NULL
                RETURN DISTINCT c.text_hash AS hash, c.embedding AS embedding
                """,
                project_id=project_id,
                model=model,
                hashes=batch,
            )
            found.update({r["hash"]: list(r["embedding"]) for r in result.records})
        return found

    # --- writes ---------------------------------------------------------------------------

    async def write_rows(
        self, query: LiteralString, rows: Sequence[dict[str, Any]], **params: Any
    ) -> None:
        for batch in _batches(rows, BATCH):

            async def work(
                tx: AsyncManagedTransaction, batch: list[dict[str, Any]] = batch
            ) -> None:
                await tx.run(query, rows=batch, **params)

            await self._graph.write_transaction(work)

    # --- reads ----------------------------------------------------------------------------

    async def fulltext(
        self, snapshot_id: str, query: str, layer: str | None, limit: int
    ) -> list[ChunkHit]:
        if not query.strip():
            return []
        return await self._filtered(_FULLTEXT, snapshot_id, layer, limit, terms=query)

    async def vector(
        self, snapshot_id: str, vector: list[float], layer: str | None, limit: int
    ) -> list[ChunkHit]:
        # Filtered inside the index: the k nearest chunks of this snapshot (and layer).
        query = _VECTOR if layer is None else _VECTOR_IN_LAYER
        result = await self._graph.read(
            query, vector=vector, snapshot=snapshot_id, layer=layer, limit=limit
        )
        return [_hit(r["node"], r["score"]) for r in result.records]

    async def lines(
        self, snapshot_id: str, path: str, start: int, end: int
    ) -> list[tuple[int, str]]:
        """Lines `start`..`end` of an indexed file, rebuilt from its chunks (already redacted)."""
        result = await self._graph.read(
            """
            MATCH (c:Chunk {snapshot_id: $snapshot, path: $path})
            WHERE c.start_line <= $end AND c.end_line >= $start
            RETURN c.start_line AS start, c.text AS text ORDER BY c.start_line
            """,
            snapshot=snapshot_id,
            path=path,
            start=start,
            end=end,
        )
        found: dict[int, str] = {}
        for record in result.records:
            for offset, line in enumerate(record["text"].splitlines()):
                number = record["start"] + offset
                if start <= number <= end:
                    found.setdefault(number, line)
        return sorted(found.items())

    async def table_definitions(
        self, snapshot_id: str, places: list[tuple[str, int]]
    ) -> list[ChunkHit]:
        """For the code at these places (path, line): the tables it reads or writes, directly or
        through what it calls, as their CREATE TABLE and the latest migrations that alter them
        (newest first, a few per table)."""
        result = await self._graph.read(
            """
            UNWIND $places AS place
            MATCH (s:Symbol {snapshot_id: $snapshot, path: place.path})
            WHERE s.start_line <= place.line AND s.end_line >= place.line
            // A handler rarely touches a table itself; its use case or store does.
            MATCH (s)-[:CALLS*0..3]->(:Symbol)-[:WRITES|READS]->(t:DbTable)
            WITH DISTINCT t
            LIMIT $tables
            CALL (t) {
                MATCH (d:Symbol)-[:DEFINES]->(t)
                MATCH (d)-[:HAS_CHUNK]->(c:Chunk)
                RETURN c, 0 AS rank
                UNION
                MATCH (c:Chunk {snapshot_id: $snapshot, layer: 'db'})
                WHERE c.path ENDS WITH '.sql' AND NOT c.path ENDS WITH '.down.sql'
                  AND toLower(c.text) =~ ($alter_prefix + toLower(t.name) + $alter_suffix)
                WITH c ORDER BY c.path DESC, c.start_line DESC LIMIT $alters
                RETURN c, 1 AS rank
            }
            RETURN DISTINCT c AS node, 1.0 AS score, rank
            ORDER BY rank, node.path, node.start_line
            """,
            snapshot=snapshot_id,
            places=[{"path": path, "line": line} for path, line in places],
            tables=8,
            alters=6,
            # Passed as parameters so no regex escape has to survive a Cypher string literal.
            alter_prefix=_ALTER_PREFIX,
            alter_suffix=r"\b.*",
        )
        return [_hit(r["node"], r["score"]) for r in result.records]

    async def inventory(self, snapshot_id: str) -> tuple[dict[str, str], set[str]]:
        """Every file with its layer, and every symbol as `path::name`."""
        files = await self._graph.read(
            "MATCH (f:File {snapshot_id: $snapshot}) RETURN f.path AS path, f.layer AS layer",
            snapshot=snapshot_id,
        )
        symbols = await self._graph.read(
            "MATCH (s:Symbol {snapshot_id: $snapshot}) RETURN s.path + '::' + s.name AS ref",
            snapshot=snapshot_id,
        )
        return (
            {r["path"]: r["layer"] for r in files.records},
            {r["ref"] for r in symbols.records},
        )

    async def _filtered(
        self, query: LiteralString, snapshot_id: str, layer: str | None, limit: int, **params: Any
    ) -> list[ChunkHit]:
        """The full-text index spans every project and snapshot, and Neo4j filters only after
        ranking. So fetch more until `limit` hits of this snapshot and layer survive, or the index
        has nothing more to give."""
        fetch = limit * self._fetch_factor
        while True:
            result = await self._graph.read(
                query, snapshot=snapshot_id, layer=layer, fetch=fetch, limit=limit, **params
            )
            record = result.records[0]
            hits = [_hit(h["node"], h["score"]) for h in record["hits"]]
            if len(hits) >= limit or record["raw"] < fetch or fetch >= MAX_FETCH:
                return hits
            fetch = min(fetch * 4, MAX_FETCH)


# `ALTER TABLE [IF EXISTS] [ONLY] [schema.]["]name`, matched on lower-cased text.
_ALTER_PREFIX = r'(?s).*alter\s+table\s+(if\s+exists\s+)?(only\s+)?([a-z_][a-z0-9_]*\.)?"?'

_FULLTEXT: LiteralString = """
CALL db.index.fulltext.queryNodes('chunk_text', $terms, {limit: $fetch}) YIELD node, score
WITH collect({node: node, score: score}) AS ranked
RETURN size(ranked) AS raw,
       [h IN ranked WHERE h.node.snapshot_id = $snapshot
                   AND ($layer IS NULL OR h.node.layer = $layer)][..$limit] AS hits
"""
_VECTOR: LiteralString = """
CYPHER 25
MATCH (c:Chunk)
  SEARCH c IN (VECTOR INDEX chunk_embedding FOR $vector WHERE c.snapshot_id = $snapshot
               LIMIT $limit) SCORE AS score
RETURN c AS node, score
"""
_VECTOR_IN_LAYER: LiteralString = """
CYPHER 25
MATCH (c:Chunk)
  SEARCH c IN (VECTOR INDEX chunk_embedding FOR $vector
               WHERE c.snapshot_id = $snapshot AND c.layer = $layer LIMIT $limit) SCORE AS score
RETURN c AS node, score
"""


_DELETE_SLICES: tuple[LiteralString, ...] = tuple(
    f"MATCH (n:{label} {{snapshot_id: $id}}) WITH n LIMIT 2000 DETACH DELETE n RETURN count(*) AS n"
    for label in ("Chunk", "Symbol", "File", "ApiRoute", "DbTable", "TraceId")
)

_LOOKUP_INDEXES: tuple[LiteralString, ...] = (
    "CREATE INDEX file_key IF NOT EXISTS FOR (f:File) ON (f.snapshot_id, f.path)",
    "CREATE INDEX symbol_key IF NOT EXISTS FOR (s:Symbol) ON (s.snapshot_id, s.id)",
    "CREATE INDEX chunk_key IF NOT EXISTS FOR (c:Chunk) ON (c.snapshot_id, c.id)",
    "CREATE INDEX route_key IF NOT EXISTS FOR (r:ApiRoute) ON (r.snapshot_id, r.method, r.path)",
    "CREATE INDEX table_key IF NOT EXISTS FOR (t:DbTable) ON (t.snapshot_id, t.name)",
    "CREATE INDEX trace_key IF NOT EXISTS FOR (t:TraceId) ON (t.snapshot_id, t.value)",
    "CREATE INDEX route_snapshot IF NOT EXISTS FOR (r:ApiRoute) ON (r.snapshot_id)",
    "CREATE INDEX table_snapshot IF NOT EXISTS FOR (t:DbTable) ON (t.snapshot_id)",
    "CREATE INDEX trace_snapshot IF NOT EXISTS FOR (t:TraceId) ON (t.snapshot_id)",
    "CREATE INDEX file_snapshot IF NOT EXISTS FOR (f:File) ON (f.snapshot_id)",
    "CREATE INDEX symbol_snapshot IF NOT EXISTS FOR (s:Symbol) ON (s.snapshot_id)",
    "CREATE INDEX chunk_snapshot IF NOT EXISTS FOR (c:Chunk) ON (c.snapshot_id)",
)


def _batches[T](rows: Iterable[T], size: int) -> Iterator[list[T]]:
    batch: list[T] = []
    for row in rows:
        batch.append(row)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def _snapshot(node: Any) -> SnapshotInfo:
    data = dict(node)
    finished = data.get("finished_at")
    return SnapshotInfo(
        id=data["id"],
        project_id=data["project_id"],
        status=data["status"],
        created_at=data["created_at"].to_native(),
        finished_at=finished.to_native() if finished else None,
        embedding_model=data.get("embedding_model", ""),
        stats=json.loads(data.get("stats") or "{}"),
    )


def _hit(node: Any, score: float) -> ChunkHit:
    data = dict(node)
    return ChunkHit(
        chunk_id=data["id"],
        symbol_id=data["symbol_id"],
        path=data["path"],
        symbol=data["symbol_name"],
        kind=data["kind"],
        layer=data["layer"],
        start_line=data["start_line"],
        end_line=data["end_line"],
        text=data["text"],
        score=float(score),
    )


def _project_gone() -> NotFound:
    return NotFound("The project was deleted while it was being indexed.", code="PROJECT_NOT_FOUND")


def as_rows(items: Iterable[Any]) -> list[dict[str, Any]]:
    return [asdict(item) for item in items]
