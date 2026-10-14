"""One indexing run: scan, parse, link, embed, write. CPU work runs in worker threads; progress is
reported through the job context, and a cancelled or failed run leaves the previous index intact.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from anyio import to_thread

from app.core.errors import InvalidInput
from app.embedding.base import Embedder
from app.graphstore.code import Neo4jCodeRepository
from app.indexing import grammars
from app.indexing.chunker import parse_file
from app.indexing.indexed import IndexedFile
from app.indexing.layers import classify
from app.indexing.links import CodeLinks, extract_links
from app.indexing.scanner import ScanReport, scan
from app.indexing.terms import search_terms
from app.jobs.runner import JobContext
from app.projects.models import Project

EMBED_BATCH = 32
# Share of the progress bar per stage; embedding dominates the time on a laptop CPU.
STAGES = {
    "scanning": (0.0, 0.05),
    "parsing": (0.05, 0.15),
    "linking": (0.15, 0.2),
    "embedding": (0.2, 0.85),
    "saving": (0.85, 1.0),
}


@dataclass(frozen=True)
class IndexInputs:
    project: Project
    known_trace_ids: frozenset[str]
    embedder: Embedder
    model_id: str


async def run_index(
    ctx: JobContext, repo: Neo4jCodeRepository, inputs: IndexInputs
) -> dict[str, Any]:
    root = Path(inputs.project.root_path)
    _progress(ctx, "scanning", 0, "Reading the project folder")
    if not await to_thread.run_sync(root.is_dir):
        raise InvalidInput(
            f"The project folder {root} is not there any more (moved, renamed or unmounted). "
            "The previous index is kept.",
            code="ROOT_MISSING",
        )
    report: ScanReport = await to_thread.run_sync(scan, root)
    if not report.files:
        # An empty result is almost always an unreadable folder, not an empty project: keep the
        # index that exists instead of replacing it with nothing.
        raise InvalidInput(
            f"No files to index were found in {root}. Check that the folder is readable. "
            "The previous index is kept.",
            code="NOTHING_TO_INDEX",
        )

    previous = await repo.current(inputs.project.id)
    _progress(ctx, "parsing", 0, f"Parsing {len(report.files)} files")
    unavailable = await to_thread.run_sync(grammars.ensure, {f.language for f in report.files})
    files = await to_thread.run_sync(_parse_all, report, inputs.project)

    _progress(ctx, "linking", 0, "Finding links between layers")
    links: CodeLinks = await to_thread.run_sync(extract_links, files, inputs.known_trace_ids)

    vectors, reused = await _embed(ctx, repo, inputs, files)

    snapshot_id = uuid4().hex
    _progress(ctx, "saving", 0, "Saving the index")
    await repo.ensure_indexes(_dimension(vectors, inputs.embedder))
    await repo.start_snapshot(inputs.project.id, snapshot_id, inputs.model_id, datetime.now(UTC))
    try:
        await _write(ctx, repo, snapshot_id, files, links, vectors)
        stats = _stats(report, files, links, reused)
        stats["warnings"] = _warnings(
            report, files, previous.stats.get("files") if previous else None, unavailable
        )
        ctx.check_cancelled()
        await repo.finish_snapshot(snapshot_id, stats, datetime.now(UTC))
    except BaseException:
        await repo.fail_snapshot(snapshot_id)
        raise
    await repo.replace_older(inputs.project.id, keep=snapshot_id)
    return {"snapshot_id": snapshot_id, "stats": stats}


def _dimension(vectors: dict[str, list[float]], embedder: Embedder) -> int:
    """The vector size, from the vectors or, when every one was reused, from the model."""
    first = next(iter(vectors.values()), None)
    if first:
        return len(first)
    (probe,) = embedder.embed(["dimension probe"])
    return len(probe)


def _parse_all(report: ScanReport, project: Project) -> list[IndexedFile]:
    return [
        IndexedFile(f, classify(f.path, project.layer_rules), parse_file(f)) for f in report.files
    ]


async def _embed(
    ctx: JobContext, repo: Neo4jCodeRepository, inputs: IndexInputs, files: list[IndexedFile]
) -> tuple[dict[str, list[float]], int]:
    chunks = {c.text_hash: c.embed_text for f in files for c in f.parsed.chunks}
    known = await repo.known_vectors(inputs.project.id, inputs.model_id, list(chunks))
    vectors = {h: v for h, v in known.items() if h in chunks}
    todo = [(h, text) for h, text in chunks.items() if h not in vectors]
    for start in range(0, len(todo), EMBED_BATCH):
        batch = todo[start : start + EMBED_BATCH]
        done = start + len(batch)
        _progress(
            ctx, "embedding", start / max(len(todo), 1), f"Embedding code {done} of {len(todo)}"
        )
        embedded = await to_thread.run_sync(inputs.embedder.embed, [text for _, text in batch])
        for (text_hash, _), vector in zip(batch, embedded, strict=True):
            vectors[text_hash] = np.asarray(vector, dtype=np.float32).tolist()
    return vectors, len(chunks) - len(todo)


async def _write(
    ctx: JobContext,
    repo: Neo4jCodeRepository,
    snapshot_id: str,
    files: list[IndexedFile],
    links: CodeLinks,
    vectors: dict[str, list[float]],
) -> None:
    steps: list[tuple[str, Any, list[dict[str, Any]]]] = [
        ("files", _FILES, [_file_row(f) for f in files]),
        ("symbols", _SYMBOLS, [_symbol_row(f, s) for f in files for s in f.parsed.symbols]),
        ("chunks", _CHUNKS, [_chunk_row(f, c, vectors) for f in files for c in f.parsed.chunks]),
        ("routes", _ROUTES, [r.__dict__ for r in links.routes]),
        ("requests", _REQUESTS, [r.__dict__ for r in links.requests]),
        ("tables", _TABLES, [{"symbol": s, "table": t} for s, t in links.table_definitions]),
        (
            "table uses",
            _TABLE_USES,
            [{"symbol": s, "table": t, "kind": k} for s, t, k in links.table_uses],
        ),
        ("styles", _STYLES, [{"symbol": s, "rule": r, "cls": c} for s, r, c in links.style_uses]),
        ("trace ids", _TRACES, [{"symbol": s, "value": v} for s, v in links.trace_mentions]),
        ("imports", _IMPORTS, [{"source": a, "target": b} for a, b in links.imports]),
        ("calls", _CALLS, [{"source": a, "target": b, "confidence": c} for a, b, c in links.calls]),
    ]
    for index, (label, query, rows) in enumerate(steps):
        _progress(ctx, "saving", index / len(steps), f"Saving {label}")
        await repo.write_rows(query, rows, snapshot=snapshot_id)


def _progress(ctx: JobContext, stage: str, fraction: float, message: str) -> None:
    start, end = STAGES[stage]
    ctx.update(stage, start + (end - start) * fraction, message)


def _file_row(f: IndexedFile) -> dict[str, Any]:
    return {
        "path": f.file.path,
        "language": f.file.language,
        "layer": str(f.layer),
        "size": f.file.size,
        "hash": f.file.sha256,
        "parse_mode": f.parsed.parse_mode,
    }


def _symbol_row(f: IndexedFile, symbol: Any) -> dict[str, Any]:
    return {
        "id": symbol.id,
        "path": symbol.path,
        "name": symbol.name,
        "kind": symbol.kind,
        "layer": str(f.layer),
        "start_line": symbol.start_line,
        "end_line": symbol.end_line,
        "signature": symbol.signature,
        "doc": symbol.doc,
    }


def _chunk_row(f: IndexedFile, chunk: Any, vectors: dict[str, list[float]]) -> dict[str, Any]:
    symbol = next(s for s in f.parsed.symbols if s.id == chunk.symbol_id)
    return {
        "id": chunk.id,
        "symbol_id": chunk.symbol_id,
        "symbol_name": symbol.name,
        "kind": symbol.kind,
        "path": chunk.path,
        "layer": str(f.layer),
        "start_line": chunk.start_line,
        "end_line": chunk.end_line,
        "text": chunk.text,
        "text_hash": chunk.text_hash,
        "search_text": search_terms(f"{chunk.path} {symbol.name} {symbol.doc or ''} {chunk.text}"),
        "embedding": vectors.get(chunk.text_hash),
    }


def _warnings(
    report: ScanReport,
    files: list[IndexedFile],
    previous_files: int | None,
    unavailable: list[str],
) -> list[str]:
    """What the user should know about this index before trusting it."""
    warnings = []
    if unavailable:
        warnings.append(
            f"No parser could be downloaded for {', '.join(unavailable)}, so those files were "
            "indexed as plain text. Run `uv run python -m app.indexing.grammars` while online."
        )
    if report.truncated:
        warnings.append(f"Only the first {len(files)} files were indexed; the folder has more.")
    failed = sum(1 for f in files if f.parsed.error)
    if failed:
        warnings.append(f"{failed} files could not be parsed and were indexed as plain text.")
    if previous_files and len(files) < previous_files / 2:
        warnings.append(
            f"This index has {len(files)} files where the previous one had {previous_files}. "
            "Check that the whole folder is still readable."
        )
    return warnings


def _stats(
    report: ScanReport, files: list[IndexedFile], links: CodeLinks, reused: int
) -> dict[str, Any]:
    return {
        "files": len(files),
        "symbols": sum(len(f.parsed.symbols) for f in files),
        "chunks": sum(len(f.parsed.chunks) for f in files),
        "reused_vectors": reused,
        "by_layer": dict(Counter(str(f.layer) for f in files)),
        "by_language": dict(Counter(f.file.language for f in files)),
        "by_parse_mode": dict(Counter(f.parsed.parse_mode for f in files)),
        "skipped": dict(Counter(reason for _, reason in report.skipped)),
        "truncated": report.truncated,
        "redacted_secrets": report.redactions,
        "links": links.stats,
    }


_FILES = """
MATCH (s:Snapshot {id: $snapshot})
UNWIND $rows AS r
CREATE (s)-[:HAS_FILE]->(:File {snapshot_id: $snapshot, path: r.path, language: r.language,
    layer: r.layer, size: r.size, hash: r.hash, parse_mode: r.parse_mode})
"""
_SYMBOLS = """
UNWIND $rows AS r
MATCH (f:File {snapshot_id: $snapshot, path: r.path})
CREATE (f)-[:CONTAINS]->(:Symbol {snapshot_id: $snapshot, id: r.id, path: r.path, name: r.name,
    kind: r.kind, layer: r.layer, start_line: r.start_line, end_line: r.end_line,
    signature: r.signature, doc: r.doc})
"""
_CHUNKS = """
UNWIND $rows AS r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol_id})
CREATE (s)-[:HAS_CHUNK]->(c:Chunk {snapshot_id: $snapshot, id: r.id, symbol_id: r.symbol_id,
    symbol_name: r.symbol_name, kind: r.kind, path: r.path, layer: r.layer,
    start_line: r.start_line, end_line: r.end_line, text: r.text, text_hash: r.text_hash,
    search_text: r.search_text})
WITH c, r WHERE r.embedding IS NOT NULL
CALL db.create.setNodeVectorProperty(c, 'embedding', r.embedding)
"""
_ROUTES = """
UNWIND $rows AS r
MERGE (route:ApiRoute {snapshot_id: $snapshot, method: r.method, path: r.normalised})
  ON CREATE SET route.examples = [r.path]
  ON MATCH SET route.examples = CASE WHEN r.path IN route.examples
                                     THEN route.examples ELSE route.examples + r.path END
WITH route, r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol_id})
FOREACH (_ IN CASE WHEN r.source = 'code' THEN [1] ELSE [] END | MERGE (s)-[:REGISTERS]->(route))
FOREACH (_ IN CASE WHEN r.source = 'openapi' THEN [1] ELSE [] END | MERGE (s)-[:DOCUMENTS]->(route))
WITH route, r WHERE r.handler_id IS NOT NULL
MATCH (h:Symbol {snapshot_id: $snapshot, id: r.handler_id})
MERGE (route)-[:HANDLED_BY]->(h)
"""
_REQUESTS = """
UNWIND $rows AS r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol_id})
MATCH (route:ApiRoute {snapshot_id: $snapshot, method: r.method, path: r.normalised})
MERGE (s)-[q:REQUESTS]->(route) SET q.confidence = r.confidence, q.line = r.line
"""
_TABLES = """
UNWIND $rows AS r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol})
MERGE (t:DbTable {snapshot_id: $snapshot, name: r.table})
MERGE (s)-[:DEFINES]->(t)
"""
_TABLE_USES = """
UNWIND $rows AS r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol})
MATCH (t:DbTable {snapshot_id: $snapshot, name: r.table})
FOREACH (_ IN CASE WHEN r.kind = 'WRITES' THEN [1] ELSE [] END | MERGE (s)-[:WRITES]->(t))
FOREACH (_ IN CASE WHEN r.kind = 'READS' THEN [1] ELSE [] END | MERGE (s)-[:READS]->(t))
"""
_STYLES = """
UNWIND $rows AS r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol})
MATCH (css:Symbol {snapshot_id: $snapshot, id: r.rule})
MERGE (s)-[u:USES_STYLE]->(css) SET u.classes = coalesce(u.classes, []) + r.cls
"""
_TRACES = """
UNWIND $rows AS r
MATCH (s:Symbol {snapshot_id: $snapshot, id: r.symbol})
MERGE (t:TraceId {snapshot_id: $snapshot, value: r.value})
MERGE (s)-[:MENTIONS_TRACE]->(t)
"""
_IMPORTS = """
UNWIND $rows AS r
MATCH (a:File {snapshot_id: $snapshot, path: r.source})
MATCH (b:File {snapshot_id: $snapshot, path: r.target})
MERGE (a)-[:IMPORTS]->(b)
"""
_CALLS = """
UNWIND $rows AS r
MATCH (a:Symbol {snapshot_id: $snapshot, id: r.source})
MATCH (b:Symbol {snapshot_id: $snapshot, id: r.target})
MERGE (a)-[c:CALLS]->(b) SET c.confidence = r.confidence
"""
