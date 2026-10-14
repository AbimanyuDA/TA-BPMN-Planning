"""Finds mapping targets in the current code snapshot: where a linked symbol, route, table or file
is now, and which targets match what the user is typing."""

from collections.abc import Sequence
from typing import Any

from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.mapping.models import Location, Target, TargetKind, TargetOption
from app.mapping.view import SnapshotRef


class Neo4jCodeLookup:
    def __init__(self, graph: GraphStore) -> None:
        self._graph = graph
        self._code = Neo4jCodeRepository(graph)

    async def snapshot(self, project_id: str) -> SnapshotRef | None:
        current = await self._code.current(project_id)
        return SnapshotRef(current.id, current.finished_at) if current else None

    async def resolve(self, snapshot_id: str, targets: Sequence[Target]) -> dict[str, Location]:
        by_kind: dict[str, list[dict[str, str]]] = {}
        for target in {t.key: t for t in targets}.values():
            by_kind.setdefault(target.kind, []).append(_row(target))
        found: dict[str, Location] = {}
        for kind, rows in by_kind.items():
            result = await self._graph.read(_RESOLVE[kind], rows=rows, snapshot=snapshot_id)
            for record in result.records:
                if record["path"] is not None:
                    found[record["key"]] = _location(record)
        return found

    async def options(
        self, snapshot_id: str, query: str, layer: str | None, limit: int
    ) -> list[TargetOption]:
        needle = query.strip().lower()
        if not needle:
            return []
        params: dict[str, Any] = {"snapshot": snapshot_id, "q": needle, "layer": layer}
        options: list[TargetOption] = []
        if layer in (None, "api"):
            options += await self._options(_ROUTE_OPTIONS, "route", limit, **params)
        if layer in (None, "db"):
            options += await self._options(_TABLE_OPTIONS, "table", limit, **params)
        options += await self._options(_SYMBOL_OPTIONS, "symbol", limit, **params)
        options += await self._options(_FILE_OPTIONS, "file", 5, **params)
        return options[:limit]

    async def _options(
        self, query: Any, kind: TargetKind, limit: int, **params: Any
    ) -> list[TargetOption]:
        result = await self._graph.read(query, limit=limit, **params)
        return [
            TargetOption(
                target=Target(kind=kind, ref=record["ref"]),
                layer=record["layer"] or "",
                location=_location(record),
            )
            for record in result.records
            if record["path"] is not None
        ]


def _row(target: Target) -> dict[str, str]:
    row = {"key": target.key, "ref": target.ref}
    if target.kind == "symbol":
        path, _, name = target.ref.partition("::")
        row |= {"path": path, "name": name}
    elif target.kind == "route":
        method, _, path = target.ref.partition(" ")
        row |= {"method": method, "path": path}
    return row


def _location(record: Any) -> Location:
    return Location(
        path=record["path"],
        start_line=record["start"] or 1,
        end_line=record["end"] or record["start"] or 1,
        symbol=record["symbol"],
        layer=record["layer"],
    )


_SYMBOL_FIELDS = (
    "s.path AS path, s.start_line AS start, s.end_line AS end, s.name AS symbol, s.layer AS layer"
)

_RESOLVE: dict[str, Any] = {
    "symbol": f"""
        UNWIND $rows AS r
        MATCH (s:Symbol {{snapshot_id: $snapshot, path: r.path}}) WHERE s.name = r.name
        WITH r, s ORDER BY s.start_line
        WITH r, collect(s)[0] AS s
        RETURN r.key AS key, {_SYMBOL_FIELDS}
    """,
    "route": f"""
        UNWIND $rows AS r
        MATCH (route:ApiRoute {{snapshot_id: $snapshot, method: r.method, path: r.path}})
        OPTIONAL MATCH (route)-[:HANDLED_BY]->(handler:Symbol)
        OPTIONAL MATCH (registrar:Symbol)-[:REGISTERS]->(route)
        OPTIONAL MATCH (spec:Symbol)-[:DOCUMENTS]->(route)
        WITH r, collect(handler)[0] AS handler, collect(registrar)[0] AS registrar,
             collect(spec)[0] AS spec
        WITH r, coalesce(handler, registrar, spec) AS s
        RETURN r.key AS key, {_SYMBOL_FIELDS}
    """,
    "table": f"""
        UNWIND $rows AS r
        MATCH (t:DbTable {{snapshot_id: $snapshot, name: r.ref}})
        OPTIONAL MATCH (definer:Symbol)-[:DEFINES]->(t)
        OPTIONAL MATCH (user:Symbol)-[:WRITES|READS]->(t)
        WITH r, collect(definer)[0] AS definer, collect(user)[0] AS user
        WITH r, coalesce(definer, user) AS s
        RETURN r.key AS key, {_SYMBOL_FIELDS}
    """,
    "file": """
        UNWIND $rows AS r
        MATCH (f:File {snapshot_id: $snapshot, path: r.ref})
        OPTIONAL MATCH (f)-[:CONTAINS]->(s:Symbol)
        WITH r, f, max(s.end_line) AS last
        RETURN r.key AS key, f.path AS path, 1 AS start, coalesce(last, 1) AS end,
               null AS symbol, f.layer AS layer
    """,
}

_SYMBOL_OPTIONS = f"""
    MATCH (s:Symbol {{snapshot_id: $snapshot}})
    WHERE ($layer IS NULL OR s.layer = $layer) AND NOT s.kind IN ['text', 'module']
      AND (toLower(s.name) CONTAINS $q OR toLower(s.path) CONTAINS $q)
    WITH s ORDER BY toLower(s.name) STARTS WITH $q DESC, size(s.name), s.path, s.start_line
    LIMIT $limit
    RETURN s.path + '::' + s.name AS ref, {_SYMBOL_FIELDS}
"""
_ROUTE_OPTIONS = f"""
    MATCH (route:ApiRoute {{snapshot_id: $snapshot}})
    WHERE toLower(route.method + ' ' + route.path) CONTAINS $q
       OR any(example IN route.examples WHERE toLower(example) CONTAINS $q)
    OPTIONAL MATCH (route)-[:HANDLED_BY]->(handler:Symbol)
    OPTIONAL MATCH (registrar:Symbol)-[:REGISTERS]->(route)
    OPTIONAL MATCH (spec:Symbol)-[:DOCUMENTS]->(route)
    WITH route, coalesce(collect(handler)[0], collect(registrar)[0], collect(spec)[0]) AS s
    ORDER BY route.path, route.method LIMIT $limit
    RETURN route.method + ' ' + route.path AS ref, {_SYMBOL_FIELDS}
"""
_TABLE_OPTIONS = f"""
    MATCH (t:DbTable {{snapshot_id: $snapshot}}) WHERE toLower(t.name) CONTAINS $q
    OPTIONAL MATCH (definer:Symbol)-[:DEFINES]->(t)
    WITH t, collect(definer)[0] AS s ORDER BY t.name LIMIT $limit
    RETURN t.name AS ref, {_SYMBOL_FIELDS}
"""
_FILE_OPTIONS = """
    MATCH (f:File {snapshot_id: $snapshot})
    WHERE ($layer IS NULL OR f.layer = $layer) AND toLower(f.path) CONTAINS $q
    WITH f ORDER BY size(f.path), f.path LIMIT $limit
    RETURN f.path AS ref, f.path AS path, 1 AS start, 1 AS end, null AS symbol, f.layer AS layer
"""
