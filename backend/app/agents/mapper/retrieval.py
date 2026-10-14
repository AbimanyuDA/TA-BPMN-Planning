"""Candidate code for one task, from three sources in the code graph:

1. symbols that cite the task's BPMN id (the strongest evidence a codebase can give);
2. hybrid search per layer for the task's name and data objects;
3. the neighbours of 1 and of the best search hits: what they call and what calls them (up to
   three hops), the routes those functions serve and the screens that call the routes, the tables
   they touch, the styles a screen uses and the tests that exercise them.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, LiteralString, Protocol

from app.agents.mapper.candidates import Candidate, TaskContext, excerpt, merge_candidates
from app.core.layers import Layer
from app.embedding.base import Embedder
from app.graphstore.code import ChunkHit, Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.mapping.models import MAPPED_LAYERS, Location, Target
from app.search.hybrid import hybrid_search

SEARCH_PER_LAYER = 4
SEED_LAYERS = (Layer.API, Layer.USECASE, Layer.UI)
WEAK_KINDS = frozenset({"text", "text_window", "module"})


class CandidateSource(Protocol):
    async def gather(self, snapshot_id: str, task: TaskContext) -> list[Candidate]: ...


@dataclass(frozen=True)
class _Seed:
    id: str
    score: float
    why: str
    anchored: bool = False  # cites the task


class Neo4jCandidateSource:
    def __init__(self, graph: GraphStore, embedder: Embedder | None) -> None:
        self._graph = graph
        self._code = Neo4jCodeRepository(graph)
        self._embedder = embedder

    async def gather(self, snapshot_id: str, task: TaskContext) -> list[Candidate]:
        found: list[Candidate] = []
        seeds: list[_Seed] = []

        for record in await self._rows(_TRACE, snapshot_id, task=task.id):
            symbol = record["s"]
            if symbol["layer"] in MAPPED_LAYERS:
                seeds.append(_Seed(symbol["id"], 1.0, f"cites {task.id}", anchored=True))
            found.append(
                _symbol_candidate(symbol, record["text"], 1.0, f"cites {task.id}", cites=True)
            )

        for layer in MAPPED_LAYERS:
            result = await hybrid_search(
                self._code,
                self._embedder,
                snapshot_id,
                task.search_text,
                layer=str(layer),
                limit=SEARCH_PER_LAYER,
            )
            for rank, hit in enumerate(result.hits, start=1):
                score = 0.55 - 0.08 * (rank - 1)
                why = f"search #{rank} in {layer} for '{task.name}'"
                found.append(candidate_from_hit(hit.chunk, score, why))
                if rank == 1 and layer in SEED_LAYERS and hit.chunk.kind not in WEAK_KINDS:
                    seeds.append(_Seed(hit.chunk.symbol_id, score, why))

        found += await self._neighbours(snapshot_id, seeds)
        return merge_candidates(found)

    async def _neighbours(self, snapshot_id: str, seeds: Sequence[_Seed]) -> list[Candidate]:
        if not seeds:
            return []
        best: dict[str, _Seed] = {}
        for seed in seeds:
            if seed.id not in best or best[seed.id].score < seed.score:
                best[seed.id] = seed
        rows = [{"id": s.id, "score": s.score, "anchored": s.anchored} for s in best.values()]
        found: list[Candidate] = []
        reached: dict[str, tuple[float, bool]] = {
            s.id: (s.score, s.anchored) for s in best.values()
        }

        def reach(symbol_id: str, score: float, anchored: bool) -> None:
            old_score, old_anchored = reached.get(symbol_id, (0.0, False))
            reached[symbol_id] = (max(old_score, score), old_anchored or anchored)

        # Up and down the call graph: a trace id cited in a store reaches the use case and the
        # handler above it; one cited in a handler reaches the use case and store below.
        for query, direction in ((_CALLEES, "→"), (_CALLERS, "←")):
            for r in await self._rows(query, snapshot_id, seeds=rows):
                # An interface edge (0.5) weakens the chain, but should not hide it.
                score = r["score"] * (0.9 ** r["hops"]) * (0.5 + 0.5 * r["confidence"])
                reach(r["t"]["id"], score, r["anchored"])
                chain = f" {direction} ".join(r["chain"])
                found.append(
                    _symbol_candidate(
                        r["t"], r["text"], score, f"call chain {chain}", anchored=r["anchored"]
                    )
                )

        reached_rows = [
            {"id": key, "score": score, "anchored": anchored}
            for key, (score, anchored) in reached.items()
        ]
        for r in await self._rows(_ROUTES, snapshot_id, seeds=reached_rows):
            score = r["score"] * 0.95
            route = Target(kind="route", ref=r["route"])
            found.append(
                Candidate(
                    layer=Layer.API,
                    target=route,
                    location=_location(r["handler"]),
                    excerpt=excerpt(r["text"] or ""),
                    signals=(f"route served by {r['handler']['name']}",),
                    score=score,
                    anchored=r["anchored"],
                )
            )
            for caller in r["callers"]:
                if caller["s"] is None:
                    continue
                ui_score = score * 0.85 * (caller["confidence"] or 1.0)
                reach(caller["s"]["id"], ui_score, r["anchored"])
                found.append(
                    _symbol_candidate(
                        caller["s"],
                        caller["text"],
                        ui_score,
                        f"calls {route.ref}",
                        anchored=r["anchored"],
                    )
                )

        touched = [
            {"id": key, "score": score, "anchored": anchored}
            for key, (score, anchored) in reached.items()
        ]
        for r in await self._rows(_TABLES, snapshot_id, seeds=touched):
            how = {"WRITES": "written", "READS": "read", "DEFINES": "defined"}[r["how"]]
            found.append(
                Candidate(
                    layer=Layer.DB,
                    target=Target(kind="table", ref=r["table"]),
                    location=_location(r["definer"] if r["definer"] is not None else r["user"]),
                    excerpt=excerpt(r["text"] or ""),
                    signals=(f"{how} by {r['user']['name']}",),
                    score=r["score"] * 0.85,
                    anchored=r["anchored"],
                )
            )
        for r in await self._rows(_STYLES, snapshot_id, seeds=touched):
            classes = ", ".join(r["classes"][:4])
            found.append(
                _symbol_candidate(
                    r["css"],
                    r["text"],
                    r["score"] * 0.75,
                    f"styles {classes} in {r['by']}",
                    anchored=r["anchored"],
                )
            )
        for r in await self._rows(_TESTS, snapshot_id, seeds=touched):
            found.append(
                _symbol_candidate(
                    r["t"],
                    r["text"],
                    r["score"] * 0.8,
                    f"tests {r['tested']}",
                    anchored=r["anchored"],
                )
            )
        return found

    async def _rows(self, query: LiteralString, snapshot_id: str, **params: Any) -> list[Any]:
        result = await self._graph.read(query, snapshot=snapshot_id, **params)
        return list(result.records)


def _location(symbol: Any) -> Location:
    return Location(
        path=symbol["path"],
        start_line=symbol["start_line"],
        end_line=symbol["end_line"],
        symbol=symbol["name"],
        layer=symbol["layer"],
    )


def _symbol_target(path: str, name: str, kind: str) -> Target:
    if kind in WEAK_KINDS:
        return Target(kind="file", ref=path)
    if kind == "sql" and name.upper().startswith("CREATE TABLE "):
        return Target(kind="table", ref=name.split()[-1])
    return Target(kind="symbol", ref=f"{path}::{name}")


def _symbol_candidate(
    symbol: Any,
    text: str | None,
    score: float,
    why: str,
    *,
    cites: bool = False,
    anchored: bool = False,
) -> Candidate:
    target = _symbol_target(symbol["path"], symbol["name"], symbol["kind"])
    layer = Layer.DB if target.kind == "table" else Layer(symbol["layer"])
    return Candidate(
        layer=layer,
        target=target,
        location=_location(symbol),
        excerpt=excerpt(text or ""),
        signals=(why,),
        score=score,
        cites_task=cites,
        anchored=anchored,
    )


def candidate_from_hit(hit: ChunkHit, score: float, why: str) -> Candidate:
    target = _symbol_target(hit.path, hit.symbol, hit.kind)
    return Candidate(
        layer=Layer.DB if target.kind == "table" else Layer(hit.layer),
        target=target,
        location=Location(
            path=hit.path,
            start_line=hit.start_line,
            end_line=hit.end_line,
            symbol=hit.symbol,
            layer=hit.layer,
        ),
        excerpt=excerpt(hit.text),
        signals=(why,),
        score=score,
    )


# The first chunk of a symbol is its head: signature, doc comment and the start of the body.
_FIRST_CHUNK = """
    CALL (s) {
        MATCH (s)-[:HAS_CHUNK]->(c:Chunk) RETURN c.text AS text ORDER BY c.start_line LIMIT 1
    }
"""

_TRACE: LiteralString = (
    """
    MATCH (:TraceId {snapshot_id: $snapshot, value: $task})<-[:MENTIONS_TRACE]-(s:Symbol)
    """
    + _FIRST_CHUNK
    + "RETURN s, text"
)

_ROUTES: LiteralString = """
    UNWIND $seeds AS seed
    MATCH (seed_symbol:Symbol {snapshot_id: $snapshot, id: seed.id})
    CALL (seed_symbol, seed) {
        MATCH (route:ApiRoute)-[:HANDLED_BY]->(seed_symbol) RETURN route
        UNION
        // A screen calls many routes; only follow them from a screen that cites the task.
        MATCH (seed_symbol)-[:REQUESTS]->(route:ApiRoute) WHERE seed.anchored RETURN route
    }
    MATCH (route)-[:HANDLED_BY]->(handler:Symbol)
    CALL (handler) {
        MATCH (handler)-[:HAS_CHUNK]->(c:Chunk) RETURN c.text AS text
        ORDER BY c.start_line LIMIT 1
    }
    OPTIONAL MATCH (caller:Symbol)-[q:REQUESTS]->(route)
    CALL (caller) {
        OPTIONAL MATCH (caller)-[:HAS_CHUNK]->(c:Chunk)
        RETURN c.text AS caller_text ORDER BY c.start_line LIMIT 1
    }
    WITH route, handler, text, max(seed.score) AS score, any(a IN collect(seed.anchored) WHERE a)
         AS anchored,
         collect(DISTINCT {s: caller, confidence: q.confidence, text: caller_text}) AS callers
    RETURN route.method + ' ' + route.path AS route, handler, text, score, anchored, callers
"""

_CALLEES: LiteralString = """
    UNWIND $seeds AS seed
    MATCH path = (s:Symbol {snapshot_id: $snapshot, id: seed.id})-[:CALLS*1..3]->(t:Symbol)
    // Helpers in the seed's own file (response writers, parsers) say nothing about the task.
    WHERE t <> s AND t.path <> s.path
    WITH t, seed, path,
         reduce(c = 1.0, r IN relationships(path) | c * coalesce(r.confidence, 1.0)) AS confidence
    ORDER BY seed.anchored DESC, seed.score * confidence DESC, length(path)
    WITH t, collect({score: seed.score, confidence: confidence, hops: length(path),
                     anchored: seed.anchored, chain: [n IN nodes(path) | n.name]})[0] AS best
    CALL (t) {
        MATCH (t)-[:HAS_CHUNK]->(c:Chunk) RETURN c.text AS text ORDER BY c.start_line LIMIT 1
    }
    RETURN t, text, best.score AS score, best.confidence AS confidence, best.hops AS hops,
           best.chain AS chain, best.anchored AS anchored
"""

_CALLERS: LiteralString = """
    UNWIND $seeds AS seed
    MATCH path = (t:Symbol)-[:CALLS*1..3]->(s:Symbol {snapshot_id: $snapshot, id: seed.id})
    WHERE t <> s AND t.path <> s.path AND t.layer <> 'test'
    WITH t, seed, path,
         reduce(c = 1.0, r IN relationships(path) | c * coalesce(r.confidence, 1.0)) AS confidence
    ORDER BY seed.anchored DESC, seed.score * confidence DESC, length(path)
    WITH t, collect({score: seed.score, confidence: confidence, hops: length(path),
                     anchored: seed.anchored, chain: reverse([n IN nodes(path) | n.name])})[0]
         AS best
    CALL (t) {
        MATCH (t)-[:HAS_CHUNK]->(c:Chunk) RETURN c.text AS text ORDER BY c.start_line LIMIT 1
    }
    RETURN t, text, best.score AS score, best.confidence AS confidence, best.hops AS hops,
           best.chain AS chain, best.anchored AS anchored
"""

_TABLES: LiteralString = """
    UNWIND $seeds AS seed
    MATCH (user:Symbol {snapshot_id: $snapshot, id: seed.id})-[r:WRITES|READS|DEFINES]->(t:DbTable)
    OPTIONAL MATCH (definer:Symbol)-[:DEFINES]->(t)
    WITH t, user, type(r) AS how, seed.score AS score, seed.anchored AS anchored,
         collect(definer)[0] AS definer
    ORDER BY anchored DESC, score DESC
    WITH t, collect({user: user, how: how, score: score, anchored: anchored, definer: definer})[0]
         AS best
    WITH t, best.user AS user, best.how AS how, best.score AS score, best.anchored AS anchored,
         best.definer AS definer
    CALL (definer) {
        OPTIONAL MATCH (definer)-[:HAS_CHUNK]->(c:Chunk)
        RETURN c.text AS text ORDER BY c.start_line LIMIT 1
    }
    RETURN t.name AS table, user, how, score, anchored, definer, text
"""

_STYLES: LiteralString = """
    UNWIND $seeds AS seed
    MATCH (ui:Symbol {snapshot_id: $snapshot, id: seed.id})-[u:USES_STYLE]->(css:Symbol)
    WITH css, max(seed.score) AS score, any(a IN collect(seed.anchored) WHERE a) AS anchored,
         collect(DISTINCT ui.name)[0] AS by,
         reduce(acc = [], cls IN collect(u.classes) | acc + cls) AS classes
    CALL (css) {
        MATCH (css)-[:HAS_CHUNK]->(c:Chunk) RETURN c.text AS text ORDER BY c.start_line LIMIT 1
    }
    RETURN css, score, anchored, by, classes, text
"""

_TESTS: LiteralString = """
    UNWIND $seeds AS seed
    MATCH (t:Symbol {snapshot_id: $snapshot, layer: 'test'})-[:CALLS]->
          (s:Symbol {snapshot_id: $snapshot, id: seed.id})
    WITH t, max(seed.score) AS score, any(a IN collect(seed.anchored) WHERE a) AS anchored,
         collect(DISTINCT s.name)[0] AS tested
    CALL (t) {
        MATCH (t)-[:HAS_CHUNK]->(c:Chunk) RETURN c.text AS text ORDER BY c.start_line LIMIT 1
    }
    RETURN t, score, anchored, tested, text
"""
