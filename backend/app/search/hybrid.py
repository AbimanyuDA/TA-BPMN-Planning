"""Hybrid code search: full-text (BM25) and vector results merged by Reciprocal Rank Fusion.

RRF uses ranks, not raw scores, because BM25 scores and cosine similarities are on different
scales (Cormack, Clarke & Büttcher 2009; k = 60 as in that paper).
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from anyio import to_thread
from neo4j import exceptions as neo4j_errors

from app.embedding.base import Embedder, EmbedderUnavailable
from app.graphstore.code import ChunkHit, Neo4jCodeRepository
from app.indexing.terms import lucene_query

logger = logging.getLogger(__name__)
RRF_K = 60


@dataclass(frozen=True)
class SearchHit:
    chunk: ChunkHit
    score: float
    fulltext_rank: int | None
    vector_rank: int | None


@dataclass(frozen=True)
class SearchResult:
    hits: tuple[SearchHit, ...]
    warnings: tuple[str, ...] = ()


def fuse(fulltext: Sequence[ChunkHit], vector: Sequence[ChunkHit], limit: int) -> list[SearchHit]:
    ranks: dict[str, dict[str, int]] = {}
    chunks: dict[str, ChunkHit] = {}
    for source, hits in (("fulltext", fulltext), ("vector", vector)):
        for rank, hit in enumerate(hits, start=1):
            ranks.setdefault(hit.chunk_id, {})[source] = rank
            chunks.setdefault(hit.chunk_id, hit)
    fused = [
        SearchHit(
            chunk=chunks[chunk_id],
            score=round(sum(1 / (RRF_K + rank) for rank in by.values()), 6),
            fulltext_rank=by.get("fulltext"),
            vector_rank=by.get("vector"),
        )
        for chunk_id, by in ranks.items()
    ]
    fused.sort(key=lambda h: (-h.score, h.chunk.path, h.chunk.start_line))
    return fused[:limit]


async def hybrid_search(
    repo: Neo4jCodeRepository,
    embedder: Embedder | None,
    snapshot_id: str,
    query: str,
    *,
    layer: str | None = None,
    limit: int = 20,
) -> SearchResult:
    fetch = max(limit * 2, 30)
    fulltext = await repo.fulltext(snapshot_id, lucene_query(query), layer, fetch)
    warnings: list[str] = []
    vector: list[ChunkHit] = []
    if embedder is not None:
        try:
            (embedded,) = await to_thread.run_sync(embedder.embed, [query])
            vector = await repo.vector(snapshot_id, [float(x) for x in embedded], layer, fetch)
        except EmbedderUnavailable as exc:
            warnings.append(f"Only text search was used: {exc}")
        except neo4j_errors.ClientError:
            # The vector index was built for another embedding model (another dimension).
            logger.warning("Vector search failed for snapshot %s", snapshot_id, exc_info=True)
            warnings.append(
                "Only text search was used: the code index was built with a different "
                "embedding model. Re-index the project to search by meaning again."
            )
    return SearchResult(tuple(fuse(fulltext, vector, limit)), tuple(warnings))
